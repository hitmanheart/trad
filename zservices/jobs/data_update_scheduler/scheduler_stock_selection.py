from __future__ import annotations

import csv
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Protocol, SupportsFloat, SupportsIndex, cast

from share.utils.runtime_parse_utils import _TRADER_CANONICAL

from .context_utils import dedup_keep_order
from .snapshot_utils import get_runtime_dir, write_json
from .state_store import DataUpdateTask

if TYPE_CHECKING:
    from share.interfaces import IMarketEnvJudge
    from trad_data.stock_pool_factory import StockPoolManagerFactoryLike

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

SCORE_RETURN_BLEND_VERSION = "selector_score_return_blend_v1"
SCORE_RETURN_BLEND_SOURCE_SCORE = "rolling_score_return_expected_score"
SCORE_RETURN_BLEND_WEIGHT = 0.05
SCORE_RETURN_BLEND_HORIZON_DAYS = 5
SCORE_RETURN_BLEND_MIN_SAMPLES = 2000
SCORE_RETURN_BLEND_BUCKET_COUNT = 10
SCORE_RETURN_BLEND_FAIL_FAST_PREFIX = "score_return_blend_unavailable_for_complete_snapshot"
STOCK_SELECTION_DATE_PARSE_EXCEPTIONS = (ValueError,)
STOCK_SELECTION_PANDAS_IMPORT_EXCEPTIONS = (ImportError, ModuleNotFoundError)
STOCK_SELECTION_DUCK_EMPTY_EXCEPTIONS = (AttributeError, TypeError, ValueError)
STOCK_SELECTION_MARKET_DATA_LOAD_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
STOCK_SELECTION_TOP_K_PARSE_EXCEPTIONS = (TypeError, ValueError, OverflowError)
STOCK_SELECTION_SCORE_PARSE_EXCEPTIONS = (TypeError, ValueError, OverflowError)
STOCK_SELECTION_REFRESH_BEST_EFFORT_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
STOCK_SELECTION_TASK_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)


class _LoggerLike(Protocol):
    def info(self, msg: str, *args: object, **kwargs: object) -> object: ...

    def warning(self, msg: str, *args: object, **kwargs: object) -> object: ...

    def error(self, msg: str, *args: object, **kwargs: object) -> object: ...


class _SchedulerConfigLike(Protocol):
    history_dir: str


class _SchedulerLike(Protocol):
    logger: _LoggerLike
    config: _SchedulerConfigLike
    market_env_judge: object | None

    def _persist_stock_selection_snapshot(self, **kwargs: object) -> dict[str, str]: ...


class _MarketDataManagerLike(Protocol):
    def load_equity_market_data(
        self,
        *,
        as_of_date: str,
        universe: list[str],
    ) -> object: ...


class _SelectionResultLike(Protocol):
    selected_symbols: object
    scores: object
    trace_id: object
    diagnostics: object
    used_moe: object


class _SelectorLike(Protocol):
    def get_performance_report(self) -> Mapping[str, object]: ...


class _WriteCandidateGenerationSnapshotFn(Protocol):
    def __call__(self, payload: object, output_path: str) -> object: ...


class _GenerateCandidatesByTraderFn(Protocol):
    def __call__(self, request: object, *, stock_pool: object, config: Mapping[str, object]) -> object: ...


class _CandidateGenerationConfigRegistryLike(Protocol):
    def ensure_bootstrap_defaults(self, *, env_tag: str) -> object: ...

    def get_challenger(self, env_tag: str) -> object: ...


class _GetCandidateGenerationConfigRegistryFn(Protocol):
    def __call__(self, *, bootstrap: bool) -> _CandidateGenerationConfigRegistryLike: ...


class _LoadEffectiveCandidateGenerationConfigFn(Protocol):
    def __call__(self, base_config: Mapping[str, object], *, env_tag: str) -> tuple[JsonDict, object]: ...


class _BuildStockSelectionRequestFn(Protocol):
    def __call__(
        self,
        *,
        trader_type: str,
        as_of_date: str,
        risk_profile: str,
        market_context: Mapping[str, object] | None = None,
        symbol_config: Mapping[str, object] | None = None,
        universe: list[str] | None = None,
        trace_id: str | None = None,
    ) -> object: ...


class _RunStockSelectionFn(Protocol):
    def __call__(self, selector: object, request: object, market_data: object) -> _SelectionResultLike: ...


class _CandidateGenerationResultLike(Protocol):
    candidate_symbols_by_trader: dict[str, list[str]]

    def to_dict(self) -> Mapping[str, object]: ...


class _CandidateGenerationConfigLike(Protocol):
    version_id: object

    def to_dict(self) -> Mapping[str, object]: ...


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _safe_float(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _safe_int(value: object, default: int) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return int(default)
    try:
        return int(value)
    except STOCK_SELECTION_TOP_K_PARSE_EXCEPTIONS:
        return int(default)


def _safe_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _candidate_generation_result(value: object) -> _CandidateGenerationResultLike:
    return cast(_CandidateGenerationResultLike, value)


def _persist_stock_selection_snapshot(scheduler: _SchedulerLike, **kwargs: object) -> dict[str, str]:
    persist = getattr(scheduler, "persist_stock_selection_snapshot", None)
    if callable(persist):
        return persist(**kwargs)
    return scheduler._persist_stock_selection_snapshot(**kwargs)  # noqa: SLF001 - compatibility with existing scheduler fakes


def _get_stock_pool_factory(scheduler: object) -> StockPoolManagerFactoryLike:
    from trad_data.stock_pool_factory import resolve_stock_pool_manager_factory

    return resolve_stock_pool_manager_factory(owner=scheduler)


def _normalize_trader_types(metadata: Mapping[str, object]) -> tuple[list[str], str]:
    trader_types_raw = metadata.get("trader_types")
    if isinstance(trader_types_raw, list) and trader_types_raw:
        normalized = [str(t).lower() for t in trader_types_raw if str(t).strip()]
    else:
        normalized = [str(metadata.get("trader_type", "stable")).lower()]
    primary = "stable" if "stable" in normalized else normalized[0]
    return normalized, primary


def _score_return_blend_safe_float(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _score_return_blend_normalize_yyyymmdd(value: object) -> str:
    return str(value or "").strip().replace("-", "")[:8]


def _score_return_blend_stock_daily_symbol_root() -> Path:
    return Path("trad_data") / "unified" / "raw" / "stock" / "stock_daily" / "symbol"


def _score_return_blend_load_close_series(symbol: str, stock_daily_symbol_root: Path) -> list[tuple[str, float]]:
    path = stock_daily_symbol_root / f"{str(symbol)}_stock_daily.csv"
    if not path.exists():
        return []
    rows: list[tuple[str, float]] = []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                day = str(row.get("trade_date") or row.get("date") or "").strip().replace("-", "")
                close = _score_return_blend_safe_float(row.get("close"))
                if len(day) == 8 and close is not None and close > 0.0:
                    rows.append((day, float(close)))
    except (OSError, UnicodeDecodeError, csv.Error):
        return []
    return sorted(dict(rows).items())


def _score_return_blend_forward_return(
    series: list[tuple[str, float]],
    *,
    as_of_yyyymmdd: str,
    horizon_days: int,
) -> float | None:
    if not series:
        return None
    start_idx: int | None = None
    as_of = _score_return_blend_normalize_yyyymmdd(as_of_yyyymmdd)
    for idx, (day, _close) in enumerate(series):
        if str(day) > as_of:
            start_idx = idx
            break
    if start_idx is None:
        return None
    end_idx = start_idx + int(max(1, horizon_days))
    if end_idx >= len(series):
        return None
    start_close = float(series[start_idx][1])
    end_close = float(series[end_idx][1])
    if start_close <= 0.0:
        return None
    return float(end_close / start_close - 1.0)


def _score_return_blend_expected_bucket_map(
    rows: list[dict[str, float]],
    *,
    bucket_count: int = SCORE_RETURN_BLEND_BUCKET_COUNT,
) -> list[dict[str, float]]:
    valid = [
        row
        for row in rows
        if _safe_float(row.get("raw_score")) is not None
        and _safe_float(row.get("return")) is not None
    ]
    if not valid:
        return []
    ordered = sorted(valid, key=lambda row: float(row["raw_score"]), reverse=True)
    total = len(ordered)
    out: list[dict[str, float]] = []
    for bucket_idx in range(bucket_count):
        start = int(bucket_idx * total / bucket_count)
        end = int((bucket_idx + 1) * total / bucket_count)
        bucket = ordered[start:end]
        if not bucket:
            continue
        scores = [float(row["raw_score"]) for row in bucket]
        returns = [float(row["return"]) for row in bucket]
        out.append(
            {
                "score_min": float(min(scores)),
                "score_max": float(max(scores)),
                "expected_return": float(sum(returns) / len(returns)),
            }
        )
    return out


def _score_return_blend_expected_score(raw_score: float, bucket_map: list[dict[str, float]]) -> float | None:
    if not bucket_map:
        return None
    for bucket in bucket_map:
        if float(bucket["score_min"]) <= float(raw_score) <= float(bucket["score_max"]):
            return float(bucket["expected_return"])
    if raw_score > max(float(bucket["score_max"]) for bucket in bucket_map):
        return float(bucket_map[0]["expected_return"])
    return float(bucket_map[-1]["expected_return"])


def _build_score_return_blend_calibration_rows(
    *,
    snapshot_root: Path,
    stock_daily_symbol_root: Path,
    as_of_date: str,
    horizon_days: int = SCORE_RETURN_BLEND_HORIZON_DAYS,
) -> dict[str, list[dict[str, float]]]:
    as_of_yyyymmdd = _score_return_blend_normalize_yyyymmdd(as_of_date)
    out: dict[str, list[dict[str, float]]] = {trader: [] for trader in _TRADER_CANONICAL}
    close_cache: dict[str, list[tuple[str, float]]] = {}
    for path in sorted(snapshot_root.glob("*_stock_selection_by_trader.json")):
        snapshot_day = _score_return_blend_normalize_yyyymmdd(path.name.split("_stock_selection_by_trader.json")[0])
        if len(snapshot_day) != 8 or snapshot_day >= as_of_yyyymmdd:
            continue
        try:
            import json

            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        by_trader = payload.get("stock_selection_by_trader") if isinstance(payload, dict) else {}
        if not isinstance(by_trader, dict):
            continue
        for trader in _TRADER_CANONICAL:
            trader_payload = by_trader.get(trader)
            if not isinstance(trader_payload, dict):
                continue
            symbols = trader_payload.get("selected_symbols")
            scores = trader_payload.get("scores")
            if not isinstance(symbols, list) or not isinstance(scores, list):
                continue
            for symbol_obj, score_obj in zip(symbols, scores, strict=False):
                symbol = str(symbol_obj or "").strip()
                raw_score = _score_return_blend_safe_float(score_obj)
                if not symbol or raw_score is None:
                    continue
                if symbol not in close_cache:
                    close_cache[symbol] = _score_return_blend_load_close_series(symbol, stock_daily_symbol_root)
                forward_return = _score_return_blend_forward_return(
                    close_cache.get(symbol, []),
                    as_of_yyyymmdd=snapshot_day,
                    horizon_days=int(horizon_days),
                )
                if forward_return is None:
                    continue
                out[str(trader)].append({"raw_score": float(raw_score), "return": float(forward_return)})
    return out


def _apply_score_return_blend_to_by_trader(
    by_trader: JsonDict,
    *,
    runtime_dir: Path,
    as_of_date: str,
    requested_trader_types: list[str],
    stock_daily_symbol_root: Path | None = None,
    weight: float = SCORE_RETURN_BLEND_WEIGHT,
    min_samples: int = SCORE_RETURN_BLEND_MIN_SAMPLES,
    horizon_days: int = SCORE_RETURN_BLEND_HORIZON_DAYS,
) -> JsonDict:
    update_latest, latest_policy = _should_refresh_canonical_latest(
        requested_trader_types=requested_trader_types,
        produced_by_trader=by_trader,
    )
    summary_by_trader: dict[str, JsonDict] = {}
    summary: JsonDict = {
        "version": SCORE_RETURN_BLEND_VERSION,
        "source_score": SCORE_RETURN_BLEND_SOURCE_SCORE,
        "weight": float(weight),
        "horizon_days": int(horizon_days),
        "min_samples": int(min_samples),
        "status": "skipped_partial_snapshot" if not update_latest else "skipped",
        "latest_policy": latest_policy,
        "by_trader": summary_by_trader,
    }
    if not update_latest:
        return summary

    snapshot_root = runtime_dir / "stock_selection_history"
    stock_root = stock_daily_symbol_root or _score_return_blend_stock_daily_symbol_root()
    calibration_rows = _build_score_return_blend_calibration_rows(
        snapshot_root=snapshot_root,
        stock_daily_symbol_root=stock_root,
        as_of_date=str(as_of_date),
        horizon_days=int(horizon_days),
    )
    payload_by_trader = {
        str(trader).lower().strip(): (trader, payload)
        for trader, payload in list(by_trader.items())
        if str(trader).strip()
    }
    candidate_updates: dict[str, JsonDict] = {}
    for trader in _TRADER_CANONICAL:
        trader_key = str(trader).lower().strip()
        trader_item = payload_by_trader.get(trader_key)
        if trader_item is None:
            summary_by_trader[trader_key] = {"status": "skipped_missing_trader_payload"}
            continue
        original_key, payload = trader_item
        if not isinstance(payload, dict):
            summary_by_trader[trader_key] = {"status": "skipped_invalid_payload"}
            continue
        symbols = [str(x) for x in (payload.get("selected_symbols") or []) if str(x)]
        scores_obj = payload.get("scores")
        if not symbols or not isinstance(scores_obj, list):
            summary_by_trader[trader_key] = {"status": "skipped_invalid_payload"}
            continue
        raw_scores: list[float] = []
        valid = True
        for score_obj in scores_obj[: len(symbols)]:
            score = _score_return_blend_safe_float(score_obj)
            if score is None:
                valid = False
                break
            raw_scores.append(float(score))
        if not valid or len(raw_scores) != len(symbols):
            summary_by_trader[trader_key] = {"status": "skipped_invalid_scores"}
            continue

        rows = calibration_rows.get(trader_key) or []
        if len(rows) < int(min_samples):
            summary_by_trader[trader_key] = {
                "status": "skipped_insufficient_calibration_samples",
                "sample_count": int(len(rows)),
            }
            continue
        bucket_map = _score_return_blend_expected_bucket_map(rows)
        expected_by_symbol: dict[str, float] = {}
        for symbol, raw_score in zip(symbols, raw_scores, strict=True):
            expected = _score_return_blend_expected_score(float(raw_score), bucket_map)
            if expected is not None:
                expected_by_symbol[str(symbol)] = float(expected)
        if not expected_by_symbol:
            summary_by_trader[trader_key] = {
                "status": "skipped_no_expected_scores",
                "sample_count": int(len(rows)),
            }
            continue
        expected_values = list(expected_by_symbol.values())
        exp_min = min(expected_values)
        exp_max = max(expected_values)
        blended_rows: list[tuple[str, float, float, float | None]] = []
        for symbol, raw_score in zip(symbols, raw_scores, strict=True):
            expected = expected_by_symbol.get(str(symbol))
            if expected is None or abs(float(exp_max) - float(exp_min)) <= 1e-12:
                normalized_expected = 0.5
            else:
                normalized_expected = (float(expected) - float(exp_min)) / (float(exp_max) - float(exp_min))
            blended = ((1.0 - float(weight)) * float(raw_score)) + (float(weight) * float(normalized_expected))
            blended_rows.append((str(symbol), float(blended), float(raw_score), expected))
        blended_rows.sort(key=lambda item: (item[1], item[0]), reverse=True)
        new_symbols = [symbol for symbol, _blended, _raw, _expected in blended_rows]
        new_scores = [float(blended) for _symbol, blended, _raw, _expected in blended_rows]
        order_mismatch_count = sum(
            1
            for idx, symbol in enumerate(symbols)
            if idx >= len(new_symbols) or str(new_symbols[idx]) != str(symbol)
        )
        diagnostics = _dict_or_empty(payload.get("diagnostics"))
        diagnostics["score_return_blend"] = {
            "status": "applied",
            "version": SCORE_RETURN_BLEND_VERSION,
            "source_score": SCORE_RETURN_BLEND_SOURCE_SCORE,
            "weight": float(weight),
            "horizon_days": int(horizon_days),
            "sample_count": int(len(rows)),
            "bucket_count": int(len(bucket_map)),
            "order_mismatch_count": int(order_mismatch_count),
            "calibrated_symbol_count": int(len(expected_by_symbol)),
            "formal_scores_replaced": True,
        }
        summary_by_trader[trader_key] = _dict_or_empty(diagnostics.get("score_return_blend"))
        candidate_updates[str(original_key)] = {
            "selected_symbols": new_symbols,
            "scores": new_scores,
            "diagnostics": diagnostics,
        }

    expected_traders = {str(trader).lower().strip() for trader in _TRADER_CANONICAL}
    applied_traders = {
        trader
        for trader, trader_summary in summary_by_trader.items()
        if trader_summary.get("status") == "applied"
    }
    if applied_traders != expected_traders:
        summary["status"] = "skipped_not_all_traders_applied"
        summary["applied_trader_count"] = int(len(applied_traders))
        summary["required_trader_count"] = int(len(expected_traders))
        trader_statuses = ",".join(
            f"{trader}:{summary_by_trader.get(trader, {}).get('status', 'missing')}"
            for trader in sorted(expected_traders)
        )
        raise RuntimeError(
            f"{SCORE_RETURN_BLEND_FAIL_FAST_PREFIX}:"
            f" applied={len(applied_traders)}/{len(expected_traders)}"
            f" trader_statuses={trader_statuses}"
        )

    for original_key, update in candidate_updates.items():
        payload = by_trader.get(original_key)
        if not isinstance(payload, dict):
            continue
        payload["selected_symbols"] = update["selected_symbols"]
        payload["scores"] = update["scores"]
        payload["score_schema_version"] = SCORE_RETURN_BLEND_VERSION
        payload["diagnostics"] = update["diagnostics"]

    summary["status"] = "applied"
    summary["applied_trader_count"] = int(len(applied_traders))
    summary["required_trader_count"] = int(len(expected_traders))
    return summary


def _is_score_return_blend_fail_fast_error(exc: BaseException) -> bool:
    return SCORE_RETURN_BLEND_FAIL_FAST_PREFIX in str(exc)


def _handle_stock_selection_snapshot_persist_error(
    *,
    task: DataUpdateTask,
    trace_id: str,
    logger: _LoggerLike,
    exc: BaseException,
) -> None:
    if _is_score_return_blend_fail_fast_error(exc):
        msg = f"正式选股快照 score-return blend 不可用，已按 fail-fast 阻断写盘: {exc}"
        task.metadata["stock_selection_score_return_blend"] = {
            "status": "failed",
            "reason": str(exc),
            "fail_fast": True,
            "formal_snapshot_write_blocked": True,
        }
        task.error_message = msg
        logger.error("[%s] %s", trace_id, msg, exc_info=True)
        raise exc
    logger.warning("[%s] 写入 StockSelector 状态快照失败: %s", trace_id, exc, exc_info=True)


def _should_refresh_canonical_latest(
    *,
    requested_trader_types: list[str] | tuple[str, ...] | None,
    produced_by_trader: Mapping[str, object] | None,
) -> tuple[bool, JsonDict]:
    canonical = {str(x).lower() for x in _TRADER_CANONICAL}
    requested = {str(x).lower() for x in (requested_trader_types or []) if str(x).strip()}
    produced = {
        str(k).lower()
        for k, v in (produced_by_trader or {}).items()
        if str(k).strip() and v is not None
    }
    requested_complete = canonical.issubset(requested)
    produced_complete = canonical.issubset(produced)
    allow = bool(requested_complete and produced_complete)
    return allow, {
        "canonical_traders": sorted(canonical),
        "requested_trader_types": sorted(requested),
        "produced_trader_types": sorted(produced),
        "requested_complete": requested_complete,
        "produced_complete": produced_complete,
        "latest_update_allowed": allow,
    }


def _build_partial_snapshot_suffix(
    *,
    requested_trader_types: list[str] | tuple[str, ...] | None,
    trace_id: str | None,
) -> str:
    trader_part = "_".join(
        sorted({str(x).lower() for x in (requested_trader_types or []) if str(x).strip()})
    ) or "unknown"
    raw_trace = str(trace_id or "run")
    safe_trace = "".join(ch if ch.isalnum() else "_" for ch in raw_trace).strip("_") or "run"
    return f"partial_{trader_part}__{safe_trace}"


def _resolve_effective_as_of_date_for_local_market_data(
    *,
    requested_as_of_date: str,
    universe_sample: list[str],
    data_manager: _MarketDataManagerLike,
    trace_id: str,
    logger: _LoggerLike,
) -> tuple[str, JsonDict]:
    """Resolve an effective as_of_date that actually exists in local SSOT.

    Background:
    - Daily workflow tasks were historically stamped with `date.today()` as_of_date.
    - Local SSOT snapshots (daily_basic / OHLCV) may lag (e.g. intraday run).
    - If we pass a date that has no local rows, `load_equity_market_data` returns
      empty/None and selection degenerates to empty.

    Contract:
    - Never fabricate dates.
    - Prefer <= requested date.
    - Make the resolution observable via returned diagnostics.
    """
    req = str(requested_as_of_date or "").strip()
    diagnostics: JsonDict = {"requested_as_of_date": req}
    if not req:
        return req, diagnostics

    def _iso_to_yyyymmdd(s: str) -> int | None:
        t = s.replace("-", "").strip()
        if len(t) >= 8 and t[:8].isdigit():
            try:
                return int(t[:8])
            except STOCK_SELECTION_DATE_PARSE_EXCEPTIONS:
                return None
        return None

    def _yyyymmdd_to_iso(n: int) -> str:
        s = f"{n:08d}"
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"

    req_ymd = _iso_to_yyyymmdd(req)
    candidates: list[str] = [req]

    # Prefer dates that exist in local daily_basic snapshots as the authoritative
    # source of "latest close date" for selection (SSOT).
    if req_ymd is not None:
        daily_dir = (
            Path("trad_data")
            / "unified"
            / "raw"
            / "stock"
            / "fundamental"
            / "daily"
        )
        if daily_dir.exists():
            available: list[int] = []
            for p in daily_dir.glob("*_fundamental.csv"):
                name = p.name
                if len(name) < 8 or not name[:8].isdigit():
                    continue
                ymd = int(name[:8])
                if ymd <= req_ymd:
                    available.append(ymd)
            available = sorted(set(available), reverse=True)
            for ymd in available:
                iso = _yyyymmdd_to_iso(ymd)
                if iso != req:
                    candidates.append(iso)
        else:
            diagnostics["daily_basic_dir_missing"] = True

    def _market_data_non_empty(market_data: object) -> bool:
        pd: ModuleType | None
        try:
            import pandas as pd  # local import to avoid module import side-effects
        except STOCK_SELECTION_PANDAS_IMPORT_EXCEPTIONS:
            pd = None

        if pd is not None and isinstance(market_data, pd.DataFrame):
            return bool(not market_data.empty)
        if isinstance(market_data, dict):
            for v in market_data.values():
                if pd is not None and isinstance(v, pd.DataFrame) and not v.empty:
                    return True
                # tolerate duck-typing if pandas is not importable (should not happen)
                if hasattr(v, "empty") and hasattr(v, "columns"):
                    try:
                        if not bool(v.empty):
                            return True
                    except STOCK_SELECTION_DUCK_EMPTY_EXCEPTIONS:
                        continue
        return False

    # Verify candidates against local market_data availability.
    sample = [str(s) for s in (universe_sample or []) if str(s).strip()][:3]
    if not sample:
        diagnostics["universe_sample_empty"] = True
        return req, diagnostics

    checked: list[str] = []
    for cand in candidates[:10]:
        checked.append(cand)
        try:
            md = data_manager.load_equity_market_data(as_of_date=str(cand), universe=sample)
        except STOCK_SELECTION_MARKET_DATA_LOAD_EXCEPTIONS as exc:  # pragma: no cover
            logger.warning("[%s] as_of_date=%s load_equity_market_data failed: %s", trace_id, cand, exc)
            continue
        if _market_data_non_empty(md):
            eff = str(cand)
            diagnostics["effective_as_of_date"] = eff
            diagnostics["candidates_checked"] = checked
            if eff != req:
                diagnostics["resolution"] = "fallback_to_local_ssot_date"
            else:
                diagnostics["resolution"] = "requested_date_ok"
            return eff, diagnostics

    # If we couldn't validate any candidate, keep requested and let downstream
    # error paths surface the issue (fail-fast, not silent).
    diagnostics["effective_as_of_date"] = req
    diagnostics["candidates_checked"] = checked
    diagnostics["resolution"] = "unresolved_keep_requested"
    return req, diagnostics


def _build_market_data_universe(
    default_universe: list[str],
    candidate_universe_by_trader: dict[str, list[str]] | None,
    challenger_candidate_universe_by_trader: dict[str, list[str]] | None,
) -> list[str]:
    if not candidate_universe_by_trader:
        return default_universe

    ordered = ["stable", "trend", "opportunistic", "explorer"]
    all_syms: list[str] = []
    for key in ordered:
        all_syms.extend(candidate_universe_by_trader.get(key) or [])
    for key in sorted([x for x in candidate_universe_by_trader.keys() if x not in ordered]):
        all_syms.extend(candidate_universe_by_trader.get(key) or [])

    if challenger_candidate_universe_by_trader:
        for key in ordered:
            all_syms.extend(challenger_candidate_universe_by_trader.get(key) or [])
        for key in sorted(
            [x for x in challenger_candidate_universe_by_trader.keys() if x not in ordered]
        ):
            all_syms.extend(challenger_candidate_universe_by_trader.get(key) or [])

    dedup = dedup_keep_order(all_syms)
    return dedup or default_universe


def _resolve_top_k(
    trader_type: str,
    max_by_trader: object,
    default_top_k: int,
) -> int:
    top_k = default_top_k
    if isinstance(max_by_trader, dict) and trader_type in max_by_trader:
        try:
            top_k = int(max_by_trader[trader_type])
        except STOCK_SELECTION_TOP_K_PARSE_EXCEPTIONS:  # pragma: no cover
            top_k = default_top_k
    return max(0, top_k)


@dataclass(frozen=True)
class CandidateGenerationOutputs:
    universe_by_trader: dict[str, list[str]] | None = None
    result: JsonDict | None = None
    version_id: str | None = None
    error: str | None = None

    challenger_universe_by_trader: dict[str, list[str]] | None = None
    challenger_result: JsonDict | None = None
    challenger_version_id: str | None = None


def _normalize_max_candidates_by_trader(metadata: Mapping[str, object]) -> dict[str, int]:
    max_candidates_by_trader = metadata.get("max_candidates_by_trader")
    if not isinstance(max_candidates_by_trader, dict):
        max_candidates_by_trader = {}

    default_max = _safe_int(metadata.get("max_candidate_symbols"), 200)
    normalized: dict[str, int] = {
        str(k).lower(): _safe_int(v, default_max) for k, v in max_candidates_by_trader.items()
    }
    normalized.setdefault("stable", default_max)
    normalized.setdefault("trend", default_max)
    normalized.setdefault("opportunistic", default_max)
    normalized.setdefault("explorer", default_max)
    return normalized


def _compute_requested_top_k_by_trader(
    *,
    trader_types: list[str],
    metadata: Mapping[str, object],
) -> dict[str, int]:
    """
    Resolve per-trader selection quota (`top_k`) from task metadata.

    Business semantics:
    - `top_k` is a selection quota target (upper bound), not a guarantee.
    - Explorer has a backward-compatible default (60) when not explicitly configured.
    """

    max_by_trader_raw = metadata.get("max_selections_by_trader") or {}
    max_by_trader: JsonDict = {}
    if isinstance(max_by_trader_raw, dict):
        # normalize key casing for consistent lookups
        max_by_trader = {str(k).lower(): v for k, v in max_by_trader_raw.items()}

    default_top_k = _safe_int(metadata.get("max_selections"), 20)
    res: dict[str, int] = {}
    for tt in trader_types:
        res[str(tt).lower()] = _resolve_top_k(
            str(tt).lower(),
            max_by_trader=max_by_trader,
            default_top_k=default_top_k,
        )
    return res


def _adjust_max_candidates_by_trader_for_top_k(
    *,
    max_candidates_by_trader: dict[str, int],
    requested_top_k_by_trader: dict[str, int],
    buffer_multiplier: int = 3,
    buffer_multiplier_by_trader: Mapping[str, object] | None = None,
    cap: int = 1200,
) -> tuple[dict[str, int], JsonDict]:
    """
    Contract guardrail (facts-only):
    Ensure per-trader candidate limits are not obviously smaller than the selection quota.

    - We *do not* fabricate symbols; we only widen the pre-converged candidate pool request.
    - We keep an upper cap to avoid loading/scanning too much in a single run.
    """

    before = {str(k).lower(): int(v) for k, v in (max_candidates_by_trader or {}).items()}
    after = dict(before)

    default_buffer_multiplier = float(buffer_multiplier)
    if default_buffer_multiplier <= 0.0:
        default_buffer_multiplier = 1.0

    raw_buffer_multiplier_by_trader = (
        buffer_multiplier_by_trader if isinstance(buffer_multiplier_by_trader, dict) else {}
    )
    effective_buffer_multiplier_by_trader: dict[str, float] = {}
    changes: JsonDict = {}
    for tt, top_k in (requested_top_k_by_trader or {}).items():
        t = str(tt).lower()
        k = int(top_k or 0)
        if k <= 0:
            continue
        tt_buffer_multiplier = default_buffer_multiplier
        raw_tt_buffer_multiplier = raw_buffer_multiplier_by_trader.get(t)
        if raw_tt_buffer_multiplier is not None:
            try:
                candidate_multiplier = float(raw_tt_buffer_multiplier)
            except (TypeError, ValueError, OverflowError):
                candidate_multiplier = default_buffer_multiplier
            if candidate_multiplier > 0.0:
                tt_buffer_multiplier = candidate_multiplier
        effective_buffer_multiplier_by_trader[t] = float(tt_buffer_multiplier)
        min_required = int(max(k, k * float(tt_buffer_multiplier)))
        min_required = int(min(int(cap), int(min_required)))
        cur = int(after.get(t, 0) or 0)
        if cur < min_required:
            after[t] = int(min_required)
            changes[t] = {
                "before": int(cur),
                "after": int(min_required),
                "top_k": int(k),
                "buffer_multiplier": float(tt_buffer_multiplier),
                "cap": int(cap),
            }

    diag: JsonDict = {
        "facts_only": True,
        "source": "zservices.jobs.data_update_scheduler.scheduler_stock_selection",
        "buffer_multiplier": float(default_buffer_multiplier),
        "buffer_multiplier_by_trader": dict(effective_buffer_multiplier_by_trader),
        "cap": int(cap),
        "max_candidates_by_trader_before": before,
        "max_candidates_by_trader_after": after,
        "changes": changes,
        "status": "changed" if changes else "ok",
    }
    return after, diag


def _persist_candidate_generation_snapshots(
    *,
    runtime_dir: Path,
    as_of_date: str,
    version_id: str | None,
    candidate_generation_result: object,
    write_candidate_generation_snapshot: _WriteCandidateGenerationSnapshotFn,
    write_root_latest: bool = True,
    history_suffix: str | None = None,
) -> None:
    root_snapshot_path = runtime_dir / "candidate_symbols_by_trader.json"
    if write_root_latest:
        root_snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        write_candidate_generation_snapshot(candidate_generation_result, str(root_snapshot_path))

    history_dir = runtime_dir / "candidate_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    history_filename = f"{as_of_date}_candidate_symbols_by_trader.json"
    if history_suffix:
        history_filename = f"{as_of_date}_candidate_symbols_by_trader__{history_suffix}.json"
    dated = history_dir / history_filename
    write_candidate_generation_snapshot(candidate_generation_result, str(dated))
    if version_id:
        versioned_filename = f"{as_of_date}_candidate_symbols_by_trader__{version_id}.json"
        if history_suffix:
            versioned_filename = (
                f"{as_of_date}_candidate_symbols_by_trader__{history_suffix}__{version_id}.json"
            )
        versioned = history_dir / versioned_filename
        write_candidate_generation_snapshot(candidate_generation_result, str(versioned))


def _persist_candidate_generation_shadow_snapshots(
    *,
    runtime_dir: Path,
    as_of_date: str,
    version_id: str,
    challenger_result: object,
    write_candidate_generation_snapshot: _WriteCandidateGenerationSnapshotFn,
) -> None:
    shadow_dir = runtime_dir / "candidate_shadow"
    shadow_dir.mkdir(parents=True, exist_ok=True)
    shadow_path = shadow_dir / "candidate_symbols_by_trader.json"
    write_candidate_generation_snapshot(challenger_result, str(shadow_path))

    history_dir = runtime_dir / "candidate_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    dated_shadow = (
        history_dir / f"{as_of_date}_candidate_symbols_by_trader__shadow_{version_id}.json"
    )
    write_candidate_generation_snapshot(challenger_result, str(dated_shadow))


def _try_run_candidate_generation(
    *,
    scheduler: _SchedulerLike,
    task: DataUpdateTask,
    trace_id: str,
    logger: _LoggerLike,
    as_of_date: str,
    universe: list[str],
    normalized_trader_types: list[str],
    generate_candidates_by_trader: _GenerateCandidatesByTraderFn,
    write_candidate_generation_snapshot: _WriteCandidateGenerationSnapshotFn,
    get_candidate_generation_config_registry: _GetCandidateGenerationConfigRegistryFn,
    load_effective_candidate_generation_config: _LoadEffectiveCandidateGenerationConfigFn,
    stock_selector_version_id: str | None = None,
    stock_selector_manifest_path: str | None = None,
    feature_set_id: str | None = None,
) -> CandidateGenerationOutputs:
    try:
        from share.contracts.candidate_generation_contracts import CandidateGenerationRequest

        factory = _get_stock_pool_factory(scheduler)
        spm = factory.get_stock_pool_manager(config_manager=None)
        if not spm.is_initialized:
            spm.initialize()
        # CandidateGeneration must consume today's completed local derived facts, not a
        # process-local StockPool retained by the general update-frequency cache.
        stock_pool = spm.build_stock_pool(as_of_date=as_of_date)
        if stock_pool is None or bool(getattr(stock_pool, "empty", True)):
            raise RuntimeError(f"candidate_generation_stock_pool_not_ready:{as_of_date}")

        env_tag = task.metadata.get("stock_selector_env_tag") or "global"
        cg_registry = get_candidate_generation_config_registry(bootstrap=True)
        cg_registry.ensure_bootstrap_defaults(env_tag=str(env_tag))
        cg_cfg, cg_version_id = load_effective_candidate_generation_config({}, env_tag=str(env_tag))
        version_id = str(cg_version_id) if cg_version_id else None
        if cg_version_id:
            cg_cfg = dict(cg_cfg)
            cg_cfg["config_version_id"] = cg_version_id

        max_candidates_by_trader = _normalize_max_candidates_by_trader(task.metadata)

        requested_top_k_by_trader = _compute_requested_top_k_by_trader(
            trader_types=normalized_trader_types,
            metadata=task.metadata,
        )
        buffer_multiplier_by_trader = task.metadata.get("candidate_generation_buffer_multiplier_by_trader")
        max_candidates_by_trader, contract_diag = _adjust_max_candidates_by_trader_for_top_k(
            max_candidates_by_trader=max_candidates_by_trader,
            requested_top_k_by_trader=requested_top_k_by_trader,
            buffer_multiplier=_safe_int(
                task.metadata.get("candidate_generation_buffer_multiplier"),
                3,
            ),
            buffer_multiplier_by_trader=(
                dict(buffer_multiplier_by_trader)
                if isinstance(buffer_multiplier_by_trader, dict)
                else None
            ),
        )
        contract_checks = task.metadata.get("stock_selection_contract_checks")
        if not isinstance(contract_checks, dict):
            contract_checks = {}
        contract_checks["candidate_generation_limits"] = contract_diag
        task.metadata["stock_selection_contract_checks"] = contract_checks
        if contract_diag.get("status") == "changed":
            for tt, ch in _dict_or_empty(contract_diag.get("changes")).items():
                change = _dict_or_empty(ch)
                logger.warning(
                    "[%s] contract: raised max_candidates_by_trader[%s] %s -> %s (top_k=%s, buffer=%s, cap=%s)",
                    trace_id,
                    str(tt),
                    change.get("before"),
                    change.get("after"),
                    change.get("top_k"),
                    change.get("buffer_multiplier"),
                    change.get("cap"),
                )

        cg_req = CandidateGenerationRequest(
            as_of_date=as_of_date,
            universe_symbols=universe,
            trader_types=normalized_trader_types,
            max_candidates_by_trader=max_candidates_by_trader,
            market_env=None,
            trace_id=trace_id,
            stock_selector_version_id=stock_selector_version_id,
            stock_selector_manifest_path=stock_selector_manifest_path,
            feature_set_id=feature_set_id,
            prediction_run_id=trace_id,
        )
        cg_res = _candidate_generation_result(
            generate_candidates_by_trader(cg_req, stock_pool=stock_pool, config=cg_cfg)
        )
        universe_by_trader = cg_res.candidate_symbols_by_trader
        result = _dict_or_empty(cg_res.to_dict())
        empty_traders = [
            trader_type
            for trader_type in normalized_trader_types
            if not list(universe_by_trader.get(trader_type) or [])
        ]
        if empty_traders:
            raise RuntimeError(
                "candidate_generation_empty_for_traders:" + ",".join(empty_traders)
            )

        runtime_dir = get_runtime_dir(scheduler.config.history_dir)
        if universe_by_trader:
            write_root_latest, latest_policy = _should_refresh_canonical_latest(
                requested_trader_types=normalized_trader_types,
                produced_by_trader=universe_by_trader,
            )
            history_suffix = None
            if not write_root_latest:
                history_suffix = _build_partial_snapshot_suffix(
                    requested_trader_types=normalized_trader_types,
                    trace_id=trace_id,
                )
            latest_policy["history_suffix"] = str(history_suffix or "")
            task.metadata["candidate_generation_latest_policy"] = latest_policy
            _persist_candidate_generation_snapshots(
                runtime_dir=runtime_dir,
                as_of_date=as_of_date,
                version_id=version_id,
                candidate_generation_result=cg_res,
                write_candidate_generation_snapshot=write_candidate_generation_snapshot,
                write_root_latest=write_root_latest,
                history_suffix=history_suffix,
            )

        challenger_universe_by_trader = None
        challenger_result = None
        challenger_version_id = None

        challenger = _dict_or_empty(cg_registry.get_challenger(str(env_tag)))
        if isinstance(challenger.get("config"), dict):
            challenger_cfg = _dict_or_empty(challenger.get("config"))
            challenger_version_id = str(challenger.get("version_id"))
            challenger_cfg["config_version_id"] = challenger_version_id
            challenger_req = CandidateGenerationRequest(
                as_of_date=as_of_date,
                universe_symbols=universe,
                trader_types=normalized_trader_types,
                max_candidates_by_trader=max_candidates_by_trader,
                market_env=None,
                trace_id=trace_id,
                stock_selector_version_id=stock_selector_version_id,
                stock_selector_manifest_path=stock_selector_manifest_path,
                feature_set_id=feature_set_id,
                prediction_run_id=trace_id,
            )
            challenger_res = _candidate_generation_result(
                generate_candidates_by_trader(
                    challenger_req,
                    stock_pool=stock_pool,
                    config=challenger_cfg,
                )
            )
            challenger_universe_by_trader = challenger_res.candidate_symbols_by_trader
            challenger_result = _dict_or_empty(challenger_res.to_dict())
            if challenger_universe_by_trader and challenger_version_id:
                _persist_candidate_generation_shadow_snapshots(
                    runtime_dir=runtime_dir,
                    as_of_date=as_of_date,
                    version_id=challenger_version_id,
                    challenger_result=challenger_res,
                    write_candidate_generation_snapshot=write_candidate_generation_snapshot,
                )

        return CandidateGenerationOutputs(
            universe_by_trader=universe_by_trader,
            result=result,
            version_id=version_id,
            challenger_universe_by_trader=challenger_universe_by_trader,
            challenger_result=challenger_result,
            challenger_version_id=challenger_version_id,
        )
    except STOCK_SELECTION_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - 观测增强兜底
        logger.warning(
            "[%s] CandidateGeneration 失败，将回退到原有候选预收敛逻辑: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        return CandidateGenerationOutputs(error=f"{type(exc).__name__}:{exc}")


def _run_selection_for_traders(
    *,
    normalized_trader_types: list[str],
    primary_trader_type: str,
    universe: list[str],
    universe_source: str,
    candidate_universe_by_trader: dict[str, list[str]] | None,
    challenger_candidate_universe_by_trader: dict[str, list[str]] | None,
    selector: _SelectorLike,
    build_stock_selection_request: _BuildStockSelectionRequestFn,
    run_stock_selection: _RunStockSelectionFn,
    as_of_date: str,
    risk_profile: str,
    trace_id: str,
    market_data: object,
    max_by_trader: object,
    default_top_k: int,
    tradable_symbols: set[str] | None = None,
    execution_short_history_calendar_lookback_days: int | None = None,
    enable_execution_short_history_filter: bool = True,
) -> tuple[JsonDict, JsonDict, JsonDict]:
    by_trader: JsonDict = {}
    shadow_by_trader: JsonDict = {}

    # Execution candidate filter (facts-only): exclude newly listed / short-history symbols early,
    # so they never enter the plan generation chain.
    history_gate_enabled = bool(enable_execution_short_history_filter) and bool(
        execution_short_history_calendar_lookback_days
    )
    history_gate_days = int(execution_short_history_calendar_lookback_days or 0)

    for tt in normalized_trader_types:
        tt_universe = universe
        tt_universe_source = universe_source
        if candidate_universe_by_trader and candidate_universe_by_trader.get(tt):
            tt_universe = candidate_universe_by_trader[tt]
            tt_universe_source = "candidate_generation"
        raw_universe_size = int(len(tt_universe))
        excluded_not_tradable = 0
        if tradable_symbols is not None and tt_universe:
            filtered = [s for s in tt_universe if str(s) in tradable_symbols]
            excluded_not_tradable = int(raw_universe_size - len(filtered))
            tt_universe = filtered
        top_k = _resolve_top_k(tt, max_by_trader=max_by_trader, default_top_k=default_top_k)

        history_gate_diag_universe: JsonDict = {}
        excluded_short_history_universe = 0
        # Only apply universe-level filtering when the list is bounded (avoid scanning the whole stock pool).
        if history_gate_enabled and tt_universe and len(tt_universe) <= 1200:
            from zservices.preflight.local_data_coverage_service import (
                classify_symbols_by_local_stock_daily_history_window,
            )

            history_gate_diag_universe = _dict_or_empty(
                classify_symbols_by_local_stock_daily_history_window(
                    symbols=[str(s) for s in tt_universe if str(s)],
                    window_end=str(as_of_date),
                    calendar_lookback_days=int(history_gate_days),
                )
            )
            excluded = set(
                str(x)
                for x in _safe_list(history_gate_diag_universe.get("excluded_symbols"))
                if str(x)
            )
            if excluded:
                before = int(len(tt_universe))
                tt_universe = [s for s in tt_universe if str(s) not in excluded]
                excluded_short_history_universe = int(before - len(tt_universe))

        request = build_stock_selection_request(
            trader_type=tt,
            as_of_date=as_of_date,
            risk_profile=risk_profile,
            market_context=None,
            symbol_config=None,
            universe=tt_universe,
            trace_id=trace_id,
        )
        result = run_stock_selection(selector, request, market_data)

        ranked_symbols = list(getattr(result, "selected_symbols", None) or [])
        ranked_scores = list(getattr(result, "scores", None) or [])

        fill_target = int(top_k)
        fill_multiplier = 3
        fill_max_scan = 1200
        fill_scanned = min(
            len(ranked_symbols),
            max(fill_target, int(fill_target * fill_multiplier)),
        )
        fill_iterations = 0

        selected: list[str] = []
        scores: list[float] = []
        diag = _dict_or_empty(getattr(result, "diagnostics", None))
        mode = diag.get("mode")
        selection_mode = str(mode) if isinstance(mode, str) and mode else "unknown"

        # Final enforcement: even if universe-level filter was skipped, never allow short-history symbols
        # into the execution snapshot. If filtering would shrink selection_count, fill from deeper ranks.
        history_gate_diag_selected: JsonDict = {}
        excluded_short_history_selected = 0
        excluded2: set[str] = set()

        if history_gate_enabled and ranked_symbols:
            from zservices.preflight.local_data_coverage_service import (
                classify_symbols_by_local_stock_daily_history_window,
            )

            while True:
                fill_iterations += 1

                candidate_symbols = [str(s) for s in ranked_symbols[:fill_scanned] if str(s)]
                candidate_scores = (
                    ranked_scores[: len(candidate_symbols)] if ranked_scores else []
                )

                history_gate_diag_selected = _dict_or_empty(
                    classify_symbols_by_local_stock_daily_history_window(
                        symbols=candidate_symbols,
                        window_end=str(as_of_date),
                        calendar_lookback_days=int(history_gate_days),
                    )
                )
                excluded2 = set(
                    str(x)
                    for x in _safe_list(history_gate_diag_selected.get("excluded_symbols"))
                    if str(x)
                )

                kept_syms: list[str] = []
                kept_scores: list[float] = []
                if excluded2:
                    for i, sym in enumerate(candidate_symbols):
                        if sym in excluded2:
                            continue
                        kept_syms.append(sym)
                        if candidate_scores and i < len(candidate_scores):
                            kept_scores.append(float(candidate_scores[i]))
                else:
                    kept_syms = candidate_symbols
                    if candidate_scores:
                        kept_scores = [
                            float(x) for x in candidate_scores[: len(kept_syms)]
                        ]

                if fill_target <= 0:
                    selected, scores = [], []
                    break

                if len(kept_syms) >= fill_target:
                    selected = kept_syms[:fill_target]
                    scores = kept_scores[:fill_target] if kept_scores else []
                    break

                # Not enough kept symbols: expand scan window (bounded), then retry.
                cap = min(len(ranked_symbols), int(fill_max_scan))
                if fill_scanned >= cap:
                    selected = kept_syms
                    scores = kept_scores if kept_scores else []
                    break
                fill_scanned = min(
                    cap, max(int(fill_scanned * 2), int(fill_target))
                )

            # Backward-friendly: count how many in the initial top_k were replaced due to short-history.
            excluded_short_history_selected = int(
                sum(1 for s in ranked_symbols[:fill_target] if str(s) in excluded2)
            )
        else:
            selected = [str(s) for s in ranked_symbols[:fill_target] if str(s)]
            if ranked_scores:
                scores = [float(x) for x in ranked_scores[: len(selected)]]

        by_trader[tt] = {
            "trader_type": tt,
            "universe_size": len(tt_universe),
            "universe_size_raw": raw_universe_size,
            "universe_excluded_not_tradable": int(excluded_not_tradable),
            "universe_excluded_short_history": int(excluded_short_history_universe),
            "universe_source": tt_universe_source,
            "selection_count": len(selected),
            "selected_symbols": selected,
            "scores": scores,
            "score_schema_version": "v2_float_aligned",
            "used_moe": bool(result.used_moe),
            "selection_mode": selection_mode,
            "diagnostics": diag,
            "execution_history_gate": {
                "enabled": bool(history_gate_enabled),
                "calendar_lookback_days": int(history_gate_days) if history_gate_enabled else 0,
                "fill_target_top_k": int(fill_target),
                "fill_multiplier": int(fill_multiplier),
                "fill_scanned": int(fill_scanned),
                "fill_max_scan": int(fill_max_scan),
                "fill_iterations": int(fill_iterations),
                "fill_status": "full"
                if fill_target > 0 and len(selected) >= fill_target
                else "shortfall",
                "universe": history_gate_diag_universe
                if isinstance(history_gate_diag_universe, dict)
                else None,
                "selected": history_gate_diag_selected
                if isinstance(history_gate_diag_selected, dict)
                else None,
                "selected_excluded_short_history": int(excluded_short_history_selected),
            },
            "trace_id": result.trace_id,
        }

        if challenger_candidate_universe_by_trader and challenger_candidate_universe_by_trader.get(
            tt
        ):
            shadow_universe = challenger_candidate_universe_by_trader.get(tt) or []
            shadow_raw_universe_size = int(len(shadow_universe))
            shadow_excluded_not_tradable = 0
            if tradable_symbols is not None and shadow_universe:
                filtered_shadow = [s for s in shadow_universe if str(s) in tradable_symbols]
                shadow_excluded_not_tradable = int(shadow_raw_universe_size - len(filtered_shadow))
                shadow_universe = filtered_shadow

            shadow_excluded_short_history_universe = 0
            shadow_history_gate_diag_universe: JsonDict = {}
            if history_gate_enabled and shadow_universe and len(shadow_universe) <= 1200:
                from zservices.preflight.local_data_coverage_service import (
                    classify_symbols_by_local_stock_daily_history_window,
                )

                shadow_history_gate_diag_universe = _dict_or_empty(
                    classify_symbols_by_local_stock_daily_history_window(
                        symbols=[str(s) for s in shadow_universe if str(s)],
                        window_end=str(as_of_date),
                        calendar_lookback_days=int(history_gate_days),
                    )
                )
                excluded = set(
                    str(x)
                    for x in _safe_list(shadow_history_gate_diag_universe.get("excluded_symbols"))
                    if str(x)
                )
                if excluded:
                    before = int(len(shadow_universe))
                    shadow_universe = [s for s in shadow_universe if str(s) not in excluded]
                    shadow_excluded_short_history_universe = int(before - len(shadow_universe))

            shadow_req = build_stock_selection_request(
                trader_type=tt,
                as_of_date=as_of_date,
                risk_profile=risk_profile,
                market_context=None,
                symbol_config=None,
                universe=shadow_universe,
                trace_id=trace_id,
            )
            shadow_res = run_stock_selection(selector, shadow_req, market_data)
            shadow_ranked_symbols = list(getattr(shadow_res, "selected_symbols", None) or [])
            shadow_ranked_scores = list(getattr(shadow_res, "scores", None) or [])

            shadow_fill_target = int(top_k)
            shadow_fill_multiplier = 3
            shadow_fill_max_scan = 1200
            shadow_fill_scanned = min(
                len(shadow_ranked_symbols),
                max(shadow_fill_target, int(shadow_fill_target * shadow_fill_multiplier)),
            )
            shadow_fill_iterations = 0

            shadow_selected: list[str] = []
            shadow_scores: list[float] = []

            shadow_history_gate_diag_selected: JsonDict = {}
            shadow_excluded_short_history_selected = 0
            shadow_excluded2: set[str] = set()
            if history_gate_enabled and shadow_ranked_symbols:
                from zservices.preflight.local_data_coverage_service import (
                    classify_symbols_by_local_stock_daily_history_window,
                )

                while True:
                    shadow_fill_iterations += 1

                    candidate_symbols = [
                        str(s)
                        for s in shadow_ranked_symbols[:shadow_fill_scanned]
                        if str(s)
                    ]
                    candidate_scores = (
                        shadow_ranked_scores[: len(candidate_symbols)]
                        if shadow_ranked_scores
                        else []
                    )

                    shadow_history_gate_diag_selected = _dict_or_empty(
                        classify_symbols_by_local_stock_daily_history_window(
                            symbols=candidate_symbols,
                            window_end=str(as_of_date),
                            calendar_lookback_days=int(history_gate_days),
                        )
                    )
                    shadow_excluded2 = set(
                        str(x)
                        for x in _safe_list(shadow_history_gate_diag_selected.get("excluded_symbols"))
                        if str(x)
                    )

                    shadow_kept_syms: list[str] = []
                    shadow_kept_scores: list[float] = []
                    if shadow_excluded2:
                        for i, sym in enumerate(candidate_symbols):
                            if sym in shadow_excluded2:
                                continue
                            shadow_kept_syms.append(sym)
                            if candidate_scores and i < len(candidate_scores):
                                shadow_kept_scores.append(float(candidate_scores[i]))
                    else:
                        shadow_kept_syms = candidate_symbols
                        if candidate_scores:
                            shadow_kept_scores = [
                                float(x)
                                for x in candidate_scores[: len(shadow_kept_syms)]
                            ]

                    if shadow_fill_target <= 0:
                        shadow_selected, shadow_scores = [], []
                        break

                    if len(shadow_kept_syms) >= shadow_fill_target:
                        shadow_selected = shadow_kept_syms[:shadow_fill_target]
                        shadow_scores = (
                            shadow_kept_scores[:shadow_fill_target] if shadow_kept_scores else []
                        )
                        break

                    cap = min(len(shadow_ranked_symbols), int(shadow_fill_max_scan))
                    if shadow_fill_scanned >= cap:
                        shadow_selected = shadow_kept_syms
                        shadow_scores = shadow_kept_scores if shadow_kept_scores else []
                        break
                    shadow_fill_scanned = min(
                        cap,
                        max(int(shadow_fill_scanned * 2), int(shadow_fill_target)),
                    )

                shadow_excluded_short_history_selected = int(
                    sum(
                        1
                        for s in shadow_ranked_symbols[:shadow_fill_target]
                        if str(s) in shadow_excluded2
                    )
                )
            else:
                shadow_selected = [
                    str(s) for s in shadow_ranked_symbols[:shadow_fill_target] if str(s)
                ]
                if shadow_ranked_scores:
                    shadow_scores = [
                        float(x) for x in shadow_ranked_scores[: len(shadow_selected)]
                    ]
            shadow_diag = _dict_or_empty(getattr(shadow_res, "diagnostics", None))
            shadow_mode = shadow_diag.get("mode")
            shadow_selection_mode = (
                str(shadow_mode) if isinstance(shadow_mode, str) and shadow_mode else "unknown"
            )
            shadow_by_trader[tt] = {
                "trader_type": tt,
                "universe_size": len(shadow_universe),
                "universe_size_raw": shadow_raw_universe_size,
                "universe_excluded_not_tradable": int(shadow_excluded_not_tradable),
                "universe_excluded_short_history": int(shadow_excluded_short_history_universe),
                "universe_source": "candidate_generation_shadow",
                "selection_count": len(shadow_selected),
                "selected_symbols": shadow_selected,
                "scores": shadow_scores,
                "score_schema_version": "v2_float_aligned",
                "used_moe": bool(shadow_res.used_moe),
                "selection_mode": shadow_selection_mode,
                "diagnostics": shadow_diag,
                "execution_history_gate": {
                    "enabled": bool(history_gate_enabled),
                    "calendar_lookback_days": int(history_gate_days) if history_gate_enabled else 0,
                    "fill_target_top_k": int(shadow_fill_target),
                    "fill_multiplier": int(shadow_fill_multiplier),
                    "fill_scanned": int(shadow_fill_scanned),
                    "fill_max_scan": int(shadow_fill_max_scan),
                    "fill_iterations": int(shadow_fill_iterations),
                    "fill_status": "full"
                    if shadow_fill_target > 0 and len(shadow_selected) >= shadow_fill_target
                    else "shortfall",
                    "universe": shadow_history_gate_diag_universe
                    if isinstance(shadow_history_gate_diag_universe, dict)
                    else None,
                    "selected": shadow_history_gate_diag_selected
                    if isinstance(shadow_history_gate_diag_selected, dict)
                    else None,
                    "selected_excluded_short_history": int(
                        shadow_excluded_short_history_selected
                    ),
                },
                "trace_id": shadow_res.trace_id,
            }

    primary = _dict_or_empty(by_trader.get(primary_trader_type) or next(iter(by_trader.values())))
    return by_trader, shadow_by_trader, primary


def _persist_stock_selection_snapshots(
    scheduler: _SchedulerLike,
    *,
    task: DataUpdateTask,
    trace_id: str,
    as_of_date: str,
    universe_source: str,
    candidate_generation_version_id: str | None,
    selector_version_id: str | None,
    selector: _SelectorLike,
    by_trader: Mapping[str, object],
    shadow_by_trader: Mapping[str, object],
    challenger_candidate_generation_version_id: str | None,
    requested_trader_types: list[str],
) -> None:
    def _default_selection_kind_for_trader(trader_type: str, selection_mode: str) -> str:
        trader = str(trader_type).lower().strip()
        mode = str(selection_mode).strip()
        if mode:
            return mode
        if trader in {"stable", "trend", "opportunistic"}:
            return trader
        if trader == "explorer":
            return "unknown_explorer"
        return "unknown"

    def _normalize_by_trader_v2(source: Mapping[str, object]) -> JsonDict:
        normalized: JsonDict = {}
        for trader_type, raw_payload in dict(source or {}).items():
            if not isinstance(raw_payload, dict):
                normalized[str(trader_type)] = raw_payload
                continue
            payload = dict(raw_payload)
            selection_mode = str(payload.get("selection_mode") or "").strip()
            selected_symbols = [str(x) for x in (payload.get("selected_symbols") or []) if str(x)]
            scores_obj = payload.get("scores")
            if isinstance(scores_obj, list):
                if scores_obj and isinstance(scores_obj[0], dict):
                    score_by_symbol: dict[str, float] = {}
                    for row in scores_obj:
                        if not isinstance(row, dict):
                            continue
                        sym = str(row.get("symbol") or row.get("ts_code") or row.get("code") or "")
                        if not sym:
                            continue
                        parsed_score = _safe_float(row.get("score"))
                        if parsed_score is None:
                            continue
                        score_by_symbol[sym] = float(parsed_score)
                    payload["scores"] = [float(score_by_symbol.get(sym, 0.0)) for sym in selected_symbols]
                elif all(isinstance(x, (int, float)) for x in scores_obj):
                    aligned_scores = [float(x) for x in scores_obj[: len(selected_symbols)]]
                    if len(aligned_scores) < len(selected_symbols):
                        aligned_scores.extend([0.0] * (len(selected_symbols) - len(aligned_scores)))
                    payload["scores"] = aligned_scores
                payload["score_schema_version"] = "v2_float_aligned"
            diagnostics = payload.get("diagnostics")
            if isinstance(diagnostics, dict):
                diagnostics = dict(diagnostics)
            else:
                diagnostics = {}
            if not str(diagnostics.get("mode") or "").strip():
                diagnostics["mode"] = "explorer" if str(trader_type).lower().strip() == "explorer" else "traditional"
            if not str(diagnostics.get("selection_kind") or "").strip():
                diagnostics["selection_kind"] = _default_selection_kind_for_trader(
                    str(trader_type),
                    selection_mode,
                )
            payload["diagnostics"] = diagnostics
            normalized[str(trader_type)] = payload
        return normalized

    by_trader_v2 = _normalize_by_trader_v2(by_trader)
    shadow_by_trader_v2 = _normalize_by_trader_v2(shadow_by_trader)
    score_return_blend_summary = _apply_score_return_blend_to_by_trader(
        by_trader_v2,
        runtime_dir=get_runtime_dir(scheduler.config.history_dir),
        as_of_date=str(as_of_date),
        requested_trader_types=list(requested_trader_types or []),
    )
    report = selector.get_performance_report()
    selector_config_meta = _dict_or_empty(task.metadata.get("stock_selector_config"))
    feature_scope_by_trader = _dict_or_empty(selector_config_meta.get("feature_scope_by_trader"))
    feature_set_version = str(selector_config_meta.get("feature_set_version") or "")
    feature_set_version_by_trader = _dict_or_empty(
        selector_config_meta.get("feature_set_version_by_trader")
    )
    price_adjustment_semantics_by_trader = _dict_or_empty(
        selector_config_meta.get("price_adjustment_semantics_by_trader")
    )
    price_input_identity_by_trader = _dict_or_empty(
        selector_config_meta.get("price_input_identity_by_trader")
    )
    if feature_set_version or feature_set_version_by_trader or feature_scope_by_trader:
        for trader_type, payload in list(by_trader_v2.items()):
            if not isinstance(payload, dict):
                continue
            payload.setdefault("stock_selector_version_id", selector_version_id)
            trader_feature_set_version = str(
                feature_set_version_by_trader.get(str(trader_type))
                or feature_set_version
                or ""
            )
            if trader_feature_set_version:
                payload.setdefault("feature_set_version", trader_feature_set_version)
            trader_price_semantics = str(
                price_adjustment_semantics_by_trader.get(str(trader_type)) or ""
            )
            if trader_price_semantics:
                payload.setdefault("price_adjustment_semantics", trader_price_semantics)
            trader_price_identity = _dict_or_empty(
                price_input_identity_by_trader.get(str(trader_type))
            )
            if trader_price_identity:
                payload.setdefault("price_input_identity", trader_price_identity)
            scope_id = str(feature_scope_by_trader.get(str(trader_type)) or "").strip()
            if scope_id:
                payload.setdefault("feature_scope_id", scope_id)
                payload.setdefault("feature_scope_signature", scope_id)
    status_snapshot = {
        "as_of_date": as_of_date,
        "env_tag": task.metadata.get("stock_selector_env_tag") or "global",
        "selector_version_id": selector_version_id,
        "feature_set_version": feature_set_version,
        "feature_set_version_by_trader": dict(feature_set_version_by_trader),
        "price_adjustment_semantics_by_trader": dict(
            price_adjustment_semantics_by_trader
        ),
        "feature_scope_by_trader": dict(feature_scope_by_trader),
        "score_return_blend": score_return_blend_summary,
        "performance_stats": report.get("performance_stats", {}),
        "selector_runtime_path_summary": report.get(
            "selector_runtime_path_summary", {}
        ),
    }

    runtime_dir = get_runtime_dir(scheduler.config.history_dir)
    write_json(runtime_dir / "stock_selector_status.json", status_snapshot)

    selection_payload = {
        "as_of_date": as_of_date,
        "snapshot_schema_version": "v2",
        "universe_source": universe_source,
        "candidate_generation_version_id": candidate_generation_version_id,
        "stock_selector_version_id": selector_version_id,
        "feature_set_version": feature_set_version,
        "feature_set_version_by_trader": dict(feature_set_version_by_trader),
        "price_adjustment_semantics_by_trader": dict(
            price_adjustment_semantics_by_trader
        ),
        "price_input_identity_by_trader": dict(price_input_identity_by_trader),
        "feature_scope_by_trader": dict(feature_scope_by_trader),
        "stock_selector_manifest_path": str(selector_config_meta.get("manifest_path") or ""),
        "stock_selector_registry_env_tag": str(task.metadata.get("stock_selector_env_tag") or "global"),
        "score_policy_version": SCORE_RETURN_BLEND_VERSION
        if str(score_return_blend_summary.get("status") or "") == "applied"
        else "v2_float_aligned",
        "score_return_blend": score_return_blend_summary,
        # Facts-only: candidate universe used to load market snapshot (for ranker training / replay).
        "candidate_universe": task.metadata.get("stock_selection_candidate_universe"),
        "candidate_universe_tradable": task.metadata.get("stock_selection_candidate_universe_tradable"),
        "stock_selection_by_trader": by_trader_v2,
        # Contract evidence (facts-only): keep quota/limit consistency checks replayable from SSOT.
        "requested_top_k_by_trader": task.metadata.get("requested_top_k_by_trader"),
        "stock_selection_contract_checks": task.metadata.get("stock_selection_contract_checks"),
        "universe_exclusions": task.metadata.get("stock_selection_universe_exclusions"),
        "trade_gate": task.metadata.get("trade_gate"),
        "trace_id": trace_id,
    }

    update_latest, latest_policy = _should_refresh_canonical_latest(
        requested_trader_types=requested_trader_types,
        produced_by_trader=by_trader_v2,
    )
    history_suffix = None
    if not update_latest:
        history_suffix = _build_partial_snapshot_suffix(
            requested_trader_types=requested_trader_types,
            trace_id=trace_id,
        )
    latest_policy["history_suffix"] = str(history_suffix or "")
    selection_payload["latest_policy"] = latest_policy
    snapshot_paths = _persist_stock_selection_snapshot(
        scheduler,
        runtime_dir=runtime_dir,
        as_of_date=as_of_date,
        payload=selection_payload,
        update_latest=update_latest,
        history_suffix=history_suffix,
    )
    task.metadata["stock_selection_snapshot_paths"] = snapshot_paths
    task.metadata["stock_selection_latest_policy"] = latest_policy
    task.metadata["stock_selection_score_return_blend"] = score_return_blend_summary

    if shadow_by_trader_v2:
        shadow_payload = {
            "as_of_date": as_of_date,
            "snapshot_schema_version": "v2",
            "universe_source": "candidate_generation_shadow",
            "candidate_generation_version_id": challenger_candidate_generation_version_id,
            "stock_selector_version_id": selector_version_id,
            "stock_selection_by_trader": shadow_by_trader_v2,
            "requested_top_k_by_trader": task.metadata.get("requested_top_k_by_trader"),
            "stock_selection_contract_checks": task.metadata.get("stock_selection_contract_checks"),
            "trace_id": trace_id,
        }
        shadow_path = (
            runtime_dir
            / "stock_selection_shadow_history"
            / f"{as_of_date}_stock_selection_by_trader.json"
        )
        write_json(shadow_path, shadow_payload)

    if update_latest:
        try:
            from zservices.preflight.structure_intent_phase1a_probe_service import (
                build_structure_intent_refresh_summary,
                generate_structure_intent_phase1a_probe_report,
            )
            from zservices.preflight.style_fit_shadow_report_service import (
                build_style_fit_shadow_refresh_summary,
                generate_style_fit_shadow_report,
            )

            fullscope_report = generate_structure_intent_phase1a_probe_report(
                snapshot_root=runtime_dir / "stock_selection_history",
                output_root=runtime_dir / "tmp" / "structure_intent_fullscope",
                latest_n=12,
                horizons=[5, 10],
                mode="phase1b_scores",
                symbol_scope="stock_daily_symbols",
                write=True,
                producer_task_type="stock_selection",
                producer_trace_id=str(trace_id or ""),
            )
            fullscope_summary = build_structure_intent_refresh_summary(fullscope_report)
            fullscope_artifacts = _dict_or_empty(fullscope_report.get("artifacts"))
            structure_summary = {
                **fullscope_summary,
                "trigger_reason": "canonical_stock_selection_snapshot_persisted",
                "symbol_scope": "stock_daily_symbols",
                "report_last": str(fullscope_artifacts.get("report_last") or ""),
                "manifest_last": str(fullscope_artifacts.get("manifest_last") or ""),
                "legacy_snapshot_candidates_refresh_retired": True,
            }
            task.metadata["structure_intent_refresh"] = structure_summary
        except STOCK_SELECTION_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - defensive
            task.metadata["structure_intent_refresh"] = {
                "status": "structure_intent_refresh_failed",
                "trigger_reason": "canonical_stock_selection_snapshot_persisted",
                "producer_task_type": "stock_selection",
                "producer_trace_id": str(trace_id or ""),
                "formal_use_allowed": False,
                "error": str(exc),
            }

        try:
            from zservices.preflight.style_fit_shadow_report_service import (
                build_style_fit_shadow_refresh_summary,
                generate_style_fit_shadow_report,
            )

            refresh_report = generate_style_fit_shadow_report(
                input_root=runtime_dir,
                output_root=runtime_dir,
                write=True,
                producer_task_type="stock_selection",
                producer_trace_id=str(trace_id or ""),
            )
            refresh_summary = build_style_fit_shadow_refresh_summary(refresh_report)
            refresh_summary["trigger_reason"] = "canonical_stock_selection_snapshot_persisted"
            refresh_summary["selector_version_id"] = str(selector_version_id or refresh_summary.get("stock_selector_version_id") or "")
            task.metadata["style_fit_shadow_refresh"] = refresh_summary
        except STOCK_SELECTION_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - defensive
            task.metadata["style_fit_shadow_refresh"] = {
                "status": "style_fit_shadow_refresh_failed",
                "trigger_reason": "canonical_stock_selection_snapshot_persisted",
                "producer_task_type": "stock_selection",
                "producer_trace_id": str(trace_id or ""),
                "error": str(exc),
                "formal_use_allowed": False,
            }
    else:
        task.metadata["structure_intent_refresh"] = {
            "status": "skipped_partial_stock_selection_snapshot",
            "trigger_reason": "canonical_latest_not_updated",
            "producer_task_type": "stock_selection",
            "producer_trace_id": str(trace_id or ""),
            "requested_trader_types": list(requested_trader_types),
            "latest_update_allowed": bool(latest_policy.get("latest_update_allowed")),
            "formal_use_allowed": False,
        }
        task.metadata["style_fit_shadow_refresh"] = {
            "status": "skipped_partial_stock_selection_snapshot",
            "trigger_reason": "canonical_latest_not_updated",
            "producer_task_type": "stock_selection",
            "producer_trace_id": str(trace_id or ""),
            "requested_trader_types": list(requested_trader_types),
            "latest_update_allowed": bool(latest_policy.get("latest_update_allowed")),
            "formal_use_allowed": False,
        }


def execute_stock_selection(scheduler: object, task: DataUpdateTask, trace_id: str) -> bool:
    """执行智能选股任务（每日工作流中唯一的生产选股调度入口）。

    当前版本：
    - 通过选股服务组件构造 StockSelectionRequest（基于股票池 SSOT）；
    - 使用 `zservices.trading.stock_selection_service.run_stock_selection` 执行选股（selector 为策略层实现）；
    - 将选股结果摘要写入 task.metadata['stock_selection']。

    生产约束（见 docs/architecture/STOCK_SELECTION_TRAINING_GOVERNANCE.md）：
    - 本方法只允许通过 StockPoolManager → UnifiedSymbolService → StockSelectionService
      获取股票 universe，不得在此处手写 symbol 列表或绕过选股官；
    - 如需在特定任务中覆盖 universe，必须通过上游配置/contract 显式传入。
    """
    scheduler_host = cast(_SchedulerLike, scheduler)
    logger = scheduler_host.logger
    try:
        from datetime import datetime as _dt

        from config import get_config_value
        from strategies.stock_selector import create_stock_selector
        from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
        from zservices.trading.candidate_generation_config.index_service import (
            get_candidate_generation_config_registry,
            load_effective_candidate_generation_config,
        )
        from zservices.trading.candidate_generation_service import (
            generate_candidates_by_trader,
            write_candidate_generation_snapshot,
        )
        from zservices.trading.stock_selection_service import (
            build_stock_selection_request,
            run_stock_selection,
        )

        logger.info("[%s] 开始智能选股任务...", trace_id)

        selector_cfg = get_config_value("stock_selector", {})
        if not isinstance(selector_cfg, dict):
            selector_cfg = {}
        selector_version_id: str | None = None

        # 如配置版本注册表中存在“当前生产版本”，在基础配置上叠加该版本配置。
        try:
            from zservices.trading.stock_selector_config_registry import (
                get_stock_selector_config_registry,
                load_effective_stock_selector_config,
            )

            env_tag = str(task.metadata.get("stock_selector_env_tag") or "global")
            selector_cfg, selector_version_id = load_effective_stock_selector_config(
                selector_cfg,
                env_tag=env_tag,
            )
            if selector_version_id:
                current_entry = (
                    get_stock_selector_config_registry(bootstrap=True).get_current(env_tag)
                    or {}
                )
                current_metadata = _dict_or_empty(current_entry.get("metadata"))
                stock_selector_config = _dict_or_empty(task.metadata.get("stock_selector_config"))
                stock_selector_config["version_id"] = selector_version_id
                stock_selector_config["feature_set_version"] = str(
                    current_metadata.get("feature_set_version") or ""
                )
                feature_set_version_by_trader = _dict_or_empty(
                    current_metadata.get("feature_set_version_by_trader")
                )
                if feature_set_version_by_trader:
                    stock_selector_config["feature_set_version_by_trader"] = (
                        feature_set_version_by_trader
                    )
                price_adjustment_semantics_by_trader = _dict_or_empty(
                    current_metadata.get("price_adjustment_semantics_by_trader")
                )
                if price_adjustment_semantics_by_trader:
                    stock_selector_config["price_adjustment_semantics_by_trader"] = (
                        price_adjustment_semantics_by_trader
                    )
                price_input_identity_by_trader = _dict_or_empty(
                    current_metadata.get("price_input_identity_by_trader")
                )
                if price_input_identity_by_trader:
                    stock_selector_config["price_input_identity_by_trader"] = (
                        price_input_identity_by_trader
                    )
                feature_scope_by_trader = _dict_or_empty(current_metadata.get("feature_scope_by_trader"))
                if feature_scope_by_trader:
                    stock_selector_config["feature_scope_by_trader"] = feature_scope_by_trader
                stock_selector_config["manifest_path"] = str(
                    current_metadata.get("manifest_path") or ""
                )
                task.metadata["stock_selector_config"] = stock_selector_config
        except STOCK_SELECTION_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:
            logger.warning(
                "[%s] 加载 StockSelector 配置版本失败，将继续使用基础配置: %s",
                trace_id,
                exc,
            )

        # Local-only (SSOT) data manager: MUST NOT trigger implicit downloads.
        data_manager = get_local_unified_data_manager()
        data_manager_like = cast(_MarketDataManagerLike, data_manager)
        selector = create_stock_selector(
            selector_cfg,
            data_manager=data_manager,
            market_judge=cast("IMarketEnvJudge | None", scheduler_host.market_env_judge),
        )
        generate_candidates_by_trader_fn = cast(_GenerateCandidatesByTraderFn, generate_candidates_by_trader)
        write_candidate_generation_snapshot_fn = cast(
            _WriteCandidateGenerationSnapshotFn,
            write_candidate_generation_snapshot,
        )
        run_stock_selection_fn = cast(_RunStockSelectionFn, run_stock_selection)

        # 构造选股请求：日期取当前日期（允许上游覆盖），universe 默认来自股票池 SSOT
        as_of_date = str(task.metadata.get("as_of_date") or _dt.now().strftime("%Y-%m-%d"))
        risk_profile = str(task.metadata.get("risk_profile") or "neutral")

        normalized_trader_types, primary_trader_type = _normalize_trader_types(task.metadata)

        # Resolve selection quota early for contract checks / diagnostics.
        requested_top_k_by_trader = _compute_requested_top_k_by_trader(
            trader_types=normalized_trader_types,
            metadata=task.metadata,
        )
        task.metadata["requested_top_k_by_trader"] = dict(requested_top_k_by_trader)

        # SSOT universe：通过 UnifiedSymbolService 获取股票池符号。
        # 生产约束：禁止使用 fallback 假数据（若触发则 fail-fast）。
        from share.contracts.symbol_service_contracts import SymbolServiceConfig, SymbolSource
        from zservices.data.unified_symbol_service import get_unified_symbol_service

        symbol_service = get_unified_symbol_service()
        if hasattr(symbol_service, "is_initialized") and not symbol_service.is_initialized:
            initialize = getattr(symbol_service, "initialize", None)
            if callable(initialize):
                initialize()

        cfg = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=True,
            config_manager=None,
        )
        res = symbol_service.get_stock_symbols(cfg)
        universe = list(res.symbols or [])
        universe_source = "stock_pool"

        if not universe:
            msg = "SSOT 股票池为空，无法执行智能选股"
            task.error_message = msg
            logger.error("[%s] %s", trace_id, msg)
            return False

        if str(res.source or "").lower() == "fallback":
            msg = "SSOT 股票池返回 fallback（疑似假数据），已拒绝继续执行"
            task.error_message = msg
            logger.error("[%s] %s", trace_id, msg)
            return False

        # Resolve as_of_date to a local-SSOT-available date to avoid producing
        # empty selection/plans when data lags (intraday run or download failure).
        requested_as_of_date = str(as_of_date)
        effective_as_of_date, as_of_diag = _resolve_effective_as_of_date_for_local_market_data(
            requested_as_of_date=requested_as_of_date,
            universe_sample=universe,
            data_manager=data_manager_like,
            trace_id=trace_id,
            logger=logger,
        )
        if effective_as_of_date and effective_as_of_date != requested_as_of_date:
            logger.warning(
                "[%s] as_of_date resolved: requested=%s -> effective=%s",
                trace_id,
                requested_as_of_date,
                effective_as_of_date,
            )
        task.metadata["as_of_date_requested"] = requested_as_of_date
        task.metadata["as_of_date_effective"] = str(effective_as_of_date)
        task.metadata["as_of_date_resolution"] = as_of_diag
        as_of_date = str(effective_as_of_date)
        task.metadata["as_of_date"] = str(as_of_date)

        # 记录 SSOT universe 快照：后续候选预收敛/交集过滤可能把 universe 收缩为 0，
        # 此时应回退到 SSOT universe（而不是引用不存在的 base_request）。
        ssot_universe = list(universe)

        task.metadata["universe_source"] = universe_source
        task.metadata["universe_count"] = int(len(universe))

        # Layer-1：候选预收敛（Candidate Generation，按 trader_type 产出候选集合）
        cg_outputs = _try_run_candidate_generation(
            scheduler=scheduler_host,
            task=task,
            trace_id=trace_id,
            logger=logger,
            as_of_date=as_of_date,
            universe=universe,
            normalized_trader_types=normalized_trader_types,
            generate_candidates_by_trader=generate_candidates_by_trader_fn,
            write_candidate_generation_snapshot=write_candidate_generation_snapshot_fn,
            get_candidate_generation_config_registry=get_candidate_generation_config_registry,
            load_effective_candidate_generation_config=load_effective_candidate_generation_config,
            stock_selector_version_id=selector_version_id,
            stock_selector_manifest_path=str(_dict_or_empty(task.metadata.get("stock_selector_config")).get("manifest_path") or ""),
            feature_set_id=str(_dict_or_empty(task.metadata.get("stock_selector_config")).get("feature_set_version") or ""),
        )
        if cg_outputs.error:
            msg = f"CandidateGeneration 数据未就绪，已停止正式选股: {cg_outputs.error}"
            logger.error("[%s] %s", trace_id, msg)
            task.error_message = msg
            task.metadata["candidate_generation_error"] = str(cg_outputs.error)
            return False
        candidate_universe_by_trader = cg_outputs.universe_by_trader
        candidate_generation_result = cg_outputs.result
        candidate_generation_version_id = cg_outputs.version_id
        challenger_candidate_universe_by_trader = cg_outputs.challenger_universe_by_trader
        challenger_candidate_generation_result = cg_outputs.challenger_result
        challenger_candidate_generation_version_id = cg_outputs.challenger_version_id

        if candidate_universe_by_trader:
            universe_source = "candidate_generation"

        if not universe:
            # 理论上不应发生（SSOT universe 非空），但候选过滤可能导致空集：回退到 SSOT
            universe = list(ssot_universe)
            universe_source = "ssot_fallback"

        market_data_universe = _build_market_data_universe(
            default_universe=universe,
            candidate_universe_by_trader=candidate_universe_by_trader,
            challenger_candidate_universe_by_trader=challenger_candidate_universe_by_trader,
        )
        # Facts-only evidence: keep the actual loaded candidate universe replayable for training/debugging.
        # (This is not a trading decision; it only records what upstream already chose.)
        task.metadata["stock_selection_candidate_universe"] = list(market_data_universe)

        # 基于统一数据管理器 + universe 加载真实行情快照
        try:
            # 使用数据管理器加载行情数据
            market_data = data_manager.load_equity_market_data(
                as_of_date=as_of_date,
                universe=market_data_universe,
            )
        except STOCK_SELECTION_MARKET_DATA_LOAD_EXCEPTIONS as exc:
            msg = f"加载统一行情数据失败: {exc}"
            logger.error("[%s] %s", trace_id, msg, exc_info=True)
            task.error_message = msg
            return False

        # 上移：在生成 stock_selection 快照之前，先用本地行情快照剔除“停牌/不可交易”标的，
        # 以减少后续无效分析，并把剔除统计写入 facts-only 证据。
        tradable_symbols: set[str] | None = None
        try:
            from share.utils.tradability_snapshot_loaders import (
                load_stk_limit_snapshot,
                load_suspend_snapshot,
            )
            from zservices.trading.stock_selection_service import (
                coerce_market_snapshot_df,
                filter_universe_tradable_as_of_snapshot,
            )

            snap = coerce_market_snapshot_df(market_data)
            yyyymmdd = str(as_of_date).replace("-", "")
            stk_limit = load_stk_limit_snapshot(yyyymmdd)
            suspended = load_suspend_snapshot(yyyymmdd)
            kept, excl_diag = filter_universe_tradable_as_of_snapshot(
                as_of_date=str(as_of_date),
                universe=list(market_data_universe),
                market_snapshot=snap,
                stk_limit=stk_limit,
                suspended=suspended,
                side="buy",
                price_field="open",
            )
            task.metadata["stock_selection_universe_exclusions"] = dict(excl_diag)
            tradable_symbols = set(str(s) for s in kept)
            task.metadata["stock_selection_candidate_universe_tradable"] = list(kept)
        except STOCK_SELECTION_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - best effort; must not block selection
            task.metadata["stock_selection_universe_exclusions"] = {
                "status": "error",
                "as_of_date": str(as_of_date),
                "reason": f"tradability_filter_error:{exc}",
                "facts_only": True,
                "source": "zservices.jobs.data_update_scheduler.scheduler_stock_selection",
            }
            tradable_symbols = None

        # 每个 trader_type 运行一次选股并截断到对应配额
        max_by_trader = _dict_or_empty(task.metadata.get("max_selections_by_trader"))
        default_top_k = _safe_int(task.metadata.get("max_selections"), 20)

        # Execution candidate history gate: exclude short-history/newly-listed symbols early.
        # Default: enabled (can be disabled per task metadata for controlled experiments).
        from zservices.trading.trading_plan_generation_service import (
            try_build_trading_plan_generation_config_from_ssot,
        )

        execution_short_history_days = int(
            try_build_trading_plan_generation_config_from_ssot().candidate_ohlcv_lookback_days
        )
        enable_execution_short_history_filter = bool(
            task.metadata.get("enable_execution_short_history_filter", True)
        )

        by_trader, shadow_by_trader, primary = _run_selection_for_traders(
            normalized_trader_types=normalized_trader_types,
            primary_trader_type=primary_trader_type,
            universe=universe,
            universe_source=universe_source,
            candidate_universe_by_trader=candidate_universe_by_trader,
            challenger_candidate_universe_by_trader=challenger_candidate_universe_by_trader,
            selector=selector,
            build_stock_selection_request=build_stock_selection_request,
            run_stock_selection=run_stock_selection_fn,
            as_of_date=as_of_date,
            risk_profile=risk_profile,
            trace_id=trace_id,
            market_data=market_data,
            max_by_trader=max_by_trader,
            default_top_k=default_top_k,
            tradable_symbols=tradable_symbols,
            execution_short_history_calendar_lookback_days=execution_short_history_days,
            enable_execution_short_history_filter=enable_execution_short_history_filter,
        )

        primary_universe_size = _safe_int(primary.get("universe_size"), 0)
        primary_selection_count = _safe_int(primary.get("selection_count"), 0)
        task.metadata["stock_selection"] = {
            "workflow_id": task.metadata.get("workflow_id"),
            "trader_type": primary.get("trader_type"),
            "universe_size": primary_universe_size,
            "universe_source": universe_source,
            "selection_count": primary_selection_count,
            "selected_symbols": _safe_list(primary.get("selected_symbols")),
            "scores": _safe_list(primary.get("scores")),
            "used_moe": primary.get("used_moe", False),
            "trace_id": primary.get("trace_id"),
        }

        task.metadata["stock_selection_by_trader"] = by_trader
        if candidate_generation_result:
            task.metadata["candidate_generation"] = candidate_generation_result
        if shadow_by_trader and challenger_candidate_generation_result:
            task.metadata["candidate_generation_shadow"] = challenger_candidate_generation_result
            task.metadata["stock_selection_shadow_by_trader"] = shadow_by_trader

        # TradeGate：只输出“可回放的门禁决策事实”，不改变任何现有交易行为（WB-1/W10 前置）
        from zservices.trading.trade_gate_service import get_trade_gate_service_factory

        gate_service = get_trade_gate_service_factory().create(gate_version_id="gate_v0")
        trade_gate_by_trader = {
            trader_type: gate_service.decide(
                as_of_date=as_of_date,
                trader_type=trader_type,
                selected_symbols=[
                    str(symbol)
                    for symbol in _safe_list(
                        _dict_or_empty(by_trader.get(trader_type)).get("selected_symbols")
                    )
                    if str(symbol)
                ],
            )
            for trader_type in normalized_trader_types
        }
        task.metadata["trade_gate"] = {
            "gate_version_id": gate_service.gate_version_id,
            "by_trader": trade_gate_by_trader,
        }

        logger.info(
            "[%s] 智能选股完成: universe_size=%d, universe_source=%s, traders=%s",
            trace_id,
            primary_universe_size,
            universe_source,
            ",".join(normalized_trader_types),
        )

        # 记录选股器性能统计的快照，供 System Introspection 消费
        try:
            _persist_stock_selection_snapshots(
                scheduler_host,
                task=task,
                trace_id=trace_id,
                as_of_date=as_of_date,
                universe_source=universe_source,
                candidate_generation_version_id=candidate_generation_version_id,
                selector_version_id=selector_version_id,
                selector=selector,
                by_trader=by_trader,
                shadow_by_trader=shadow_by_trader,
                challenger_candidate_generation_version_id=challenger_candidate_generation_version_id,
                requested_trader_types=normalized_trader_types,
            )
        except RuntimeError as exc:
            _handle_stock_selection_snapshot_persist_error(
                task=task,
                trace_id=trace_id,
                logger=logger,
                exc=exc,
            )
        except STOCK_SELECTION_REFRESH_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover - 观测增强兜底
            _handle_stock_selection_snapshot_persist_error(
                task=task,
                trace_id=trace_id,
                logger=logger,
                exc=exc,
            )

        return True

    except STOCK_SELECTION_TASK_EXCEPTIONS as e:  # pragma: no cover
        logger.error("[%s] 智能选股任务执行失败: %s", trace_id, e, exc_info=True)
        task.error_message = str(e)
        return False
