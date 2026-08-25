# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_auto_exclusions.py
# 文件: trading_plan_generation_service_auto_exclusions.py
# 职责: 本地数据 preflight 的 auto-exclusions（facts-only）实现下沉。

from __future__ import annotations

from collections.abc import Container, Mapping
from typing import TYPE_CHECKING, Protocol, cast

if TYPE_CHECKING:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

JsonDict = dict[str, object]


class _DataManagerLike(Protocol):
    def get_stock_data(self, *, symbol: str, start_date: str, end_date: str) -> object: ...


class _IndexableLike(Protocol):
    def __getitem__(self, index: int) -> object: ...


class _SeriesLike(Protocol):
    iloc: _IndexableLike


class _VolumeFrameLike(Protocol):
    columns: Container[str]

    def __getitem__(self, key: str) -> _SeriesLike: ...


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return dict(cast(JsonDict, value))


def _list_or_empty(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _float_or_none(value: object) -> float | None:
    if value is None or not isinstance(value, (str, int, float)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _last_volume_or_none(frame: object) -> float | None:
    frame_like = cast(_VolumeFrameLike, frame)
    try:
        columns = frame_like.columns
    except AttributeError:
        return None
    if "volume" not in columns:
        return None
    try:
        series = frame_like["volume"]
        return _float_or_none(series.iloc[-1])
    except (TypeError, ValueError, OverflowError, IndexError, AttributeError):
        return None


def _compute_auto_exclusions_for_snapshot(
    *,
    snapshot: Mapping[str, object],
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: object | None,
) -> tuple[set[str], JsonDict]:
    """Compute local-only, facts-only symbol exclusions for a stock-selection snapshot.

    Goals (long-term clean path):
    - 防止“短股/缺数据”静默进入计划生成（影响可执行性与评估口径）。
    - 明确剔除“停牌/不可交易（as_of 当日 volume<=0 或无 bar）”标的。
    - 输出 diagnostics（facts-only），用于 UI/报告解释与后续数据补齐治理。
    """
    import zservices.trading.trading_plan_generation_service as svc

    _normalize_iso_ymd = svc.normalize_iso_ymd
    _dedup_keep_order = svc.dedup_keep_order
    _extract_scores_from_stock_selection_snapshot = svc.extract_scores_from_stock_selection_snapshot

    diag: JsonDict = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "candidate_symbols_checked": 0,
        "excluded_total": 0,
        "excluded_behind": 0,
        "excluded_insufficient_history": 0,
        "excluded_not_tradable_as_of": 0,
        "excluded_preview": [],
        "facts_only": True,
        "source": "zservices.trading.trading_plan_generation_service",
    }

    if data_manager is None:
        diag["status"] = "skipped"
        diag["reason"] = "data_manager_missing"
        return set(), diag

    as_of_iso = _normalize_iso_ymd(str(as_of_date))
    if as_of_iso is None:
        diag["status"] = "skipped"
        diag["reason"] = "invalid_as_of_date"
        return set(), diag

    # Collect a bounded set of symbols that could realistically become orders.
    by_trader = snapshot.get("stock_selection_by_trader")
    if not isinstance(by_trader, dict) or not by_trader:
        diag["status"] = "skipped"
        diag["reason"] = "empty_snapshot"
        return set(), diag

    preflight_candidates: list[str] = []
    for tr, payload in by_trader.items():
        if not isinstance(payload, dict):
            continue
        payload_map = _dict_or_empty(payload)
        syms_obj = _list_or_empty(payload_map.get("selected_symbols"))
        if not syms_obj:
            continue
        scores_map = _extract_scores_from_stock_selection_snapshot(dict(snapshot), trader_type=str(tr))
        syms = [str(s).strip() for s in syms_obj if str(s).strip()]
        if scores_map:
            syms = [s for s in syms if (_float_or_none(scores_map.get(s, 0.0)) or 0.0) > 0.0]
        eval_syms = _select_eval_candidates(syms, scores_map, cap=int(cfg.max_candidate_eval_per_trader))
        preflight_candidates.extend(eval_syms)

    # De-dup (keep order stable-ish).
    candidates = _dedup_keep_order([str(s) for s in preflight_candidates if str(s)])
    diag["candidate_symbols_checked"] = int(len(candidates))
    if not candidates:
        diag["status"] = "skipped"
        diag["reason"] = "no_candidates"
        return set(), diag

    excluded: set[str] = set()
    # 1) Short-history gate (180 calendar days lookback; allow <=N exclusions; otherwise fail-fast).
    if bool(getattr(cfg, "enable_local_market_data_preflight", True)):
        try:
            from zservices.preflight.local_data_coverage_service import (
                LocalMarketDataCoverageError,
                ensure_local_stock_daily_covers_trading_day_window,
            )

            pre_raw = ensure_local_stock_daily_covers_trading_day_window(
                symbols=list(candidates),
                window_end=str(as_of_iso),
                horizon_trading_days=int(cfg.offline_eval_horizon),
                calendar_lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                max_insufficient_history_symbols=int(cfg.local_market_data_max_insufficient_history_symbols),
                max_behind_symbols=int(cfg.local_market_data_max_behind_symbols),
                sample_limit=max(200, int(len(candidates))),
                use_cache=True,
                write_report=False,
            )
            pre = _dict_or_empty(pre_raw)
            excluded_insuf = _list_or_empty(pre.get("excluded_symbols_insufficient_history"))
            excluded_behind = _list_or_empty(pre.get("excluded_symbols_behind"))
            excl_set: set[str] = set()
            s1 = {str(s).strip() for s in excluded_insuf if str(s).strip()}
            excl_set |= s1
            diag["excluded_insufficient_history"] = int(len(s1))
            s2 = {str(s).strip() for s in excluded_behind if str(s).strip()}
            excl_set |= s2
            diag["excluded_behind"] = int(len(s2))
            if excl_set:
                excluded.update(excl_set)
            # Keep a small, stable preflight summary for explainability.
            diag["preflight"] = {
                "status": str(pre.get("status") or ""),
                "need_start_yyyymmdd": pre.get("need_start_yyyymmdd"),
                "need_end_yyyymmdd": pre.get("need_end_yyyymmdd"),
                "behind_count": pre.get("behind_count"),
                "insufficient_history": pre.get("insufficient_history"),
                "excluded_symbols_count": pre.get("excluded_symbols_count"),
                "max_insufficient_allowed": int(cfg.local_market_data_max_insufficient_history_symbols),
                "max_behind_allowed": int(cfg.local_market_data_max_behind_symbols),
                "degraded": bool(pre.get("degraded")),
            }
        except LocalMarketDataCoverageError as exc:
            # Fail-fast: missing/behind/too-many-short-history must block plan export.
            diag["status"] = "error"
            diag["reason"] = "local_market_data_preflight_failed"
            diag["preflight_error"] = _dict_or_empty(getattr(exc, "diag", {"error": str(exc)}))
            return set(), diag
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            diag["status"] = "error"
            diag["reason"] = f"local_market_data_preflight_error:{exc}"
            return set(), diag

    # 2) Tradability gate on as_of_date (停牌/不可交易：volume<=0 or missing bar).
    not_tradable: list[str] = []
    for sym in candidates:
        if sym in excluded:
            continue
        try:
            df = cast(_DataManagerLike, data_manager).get_stock_data(
                symbol=str(sym),
                start_date=str(as_of_iso),
                end_date=str(as_of_iso),
            )
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
            df = None
        if df is None or getattr(df, "empty", True):
            not_tradable.append(str(sym))
            continue
        # UnifiedDataManager returns trade_date indexed data; single-row window is expected here.
        vol = _last_volume_or_none(df)
        if vol is not None and vol <= 0.0:
            not_tradable.append(str(sym))
    if not_tradable:
        excluded.update({str(s).strip() for s in not_tradable if str(s).strip()})
        diag["excluded_not_tradable_as_of"] = int(len(not_tradable))

    diag["excluded_total"] = int(len(excluded))
    diag["excluded_preview"] = sorted(list(excluded))[:10]
    diag["status"] = "success"
    return excluded, diag




def _select_eval_candidates(
    symbols: list[str],
    scores_by_symbol: dict[str, float],
    *,
    cap: int,
) -> list[str]:
    """Select a bounded candidate list for local OHLCV evaluation (NOT orders)."""
    import zservices.trading.trading_plan_generation_service as svc

    _dedup_keep_order = svc.dedup_keep_order

    syms = _dedup_keep_order([str(s) for s in symbols if str(s)])
    limit = int(max(0, cap))
    if limit <= 0 or not syms:
        return []
    if not scores_by_symbol:
        return syms[:limit]

    scored: list[tuple[str, float]] = []
    for sym in syms:
        try:
            scored.append((sym, float(scores_by_symbol.get(sym, 0.0) or 0.0)))
        except (TypeError, ValueError, OverflowError):
            scored.append((sym, 0.0))
    scored.sort(key=lambda x: x[1], reverse=True)
    return [s for s, _ in scored[:limit] if s]




def _compute_auto_exclusions_for_symbol_list(
    *,
    symbols: list[str],
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: object | None,
    context: Mapping[str, object],
) -> tuple[set[str], JsonDict]:
    """Local-only, facts-only exclusions for a plain symbol list.

    Reuse the same D1/D2 semantics as snapshot preflight:
    - short-history gate (180 calendar days lookback; allow <=N exclusions; else fail-fast)
    - as_of tradability gate (missing bar / volume<=0 => exclude)
    """
    import zservices.trading.trading_plan_generation_service as svc

    _normalize_iso_ymd = svc.normalize_iso_ymd
    _dedup_keep_order = svc.dedup_keep_order

    diag: JsonDict = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "symbols_checked": 0,
        "excluded_total": 0,
        "excluded_behind": 0,
        "excluded_insufficient_history": 0,
        "excluded_not_tradable_as_of": 0,
        "excluded_preview": [],
        "facts_only": True,
        "source": "zservices.trading.trading_plan_generation_service",
        "context": dict(context or {}),
    }

    if data_manager is None:
        diag["status"] = "skipped"
        diag["reason"] = "data_manager_missing"
        return set(), diag

    as_of_iso = _normalize_iso_ymd(str(as_of_date))
    if as_of_iso is None:
        diag["status"] = "skipped"
        diag["reason"] = "invalid_as_of_date"
        return set(), diag

    candidates = _dedup_keep_order([str(s).strip() for s in (symbols or []) if str(s).strip()])
    diag["symbols_checked"] = int(len(candidates))
    if not candidates:
        diag["status"] = "skipped"
        diag["reason"] = "empty_symbols"
        return set(), diag

    excluded: set[str] = set()

    # 1) Short-history gate (same as snapshot preflight).
    if bool(getattr(cfg, "enable_local_market_data_preflight", True)):
        try:
            from zservices.preflight.local_data_coverage_service import (
                LocalMarketDataCoverageError,
                ensure_local_stock_daily_covers_trading_day_window,
            )

            pre_raw = ensure_local_stock_daily_covers_trading_day_window(
                symbols=list(candidates),
                window_end=str(as_of_iso),
                horizon_trading_days=int(cfg.offline_eval_horizon),
                calendar_lookback_days=int(cfg.candidate_ohlcv_lookback_days),
                max_insufficient_history_symbols=int(cfg.local_market_data_max_insufficient_history_symbols),
                max_behind_symbols=int(cfg.local_market_data_max_behind_symbols),
                sample_limit=max(200, int(len(candidates))),
                use_cache=True,
                write_report=False,
            )
            pre = _dict_or_empty(pre_raw)
            excluded_insuf = _list_or_empty(pre.get("excluded_symbols_insufficient_history"))
            excluded_behind = _list_or_empty(pre.get("excluded_symbols_behind"))
            excl_set: set[str] = set()
            s1 = {str(s).strip() for s in excluded_insuf if str(s).strip()}
            excl_set |= s1
            diag["excluded_insufficient_history"] = int(len(s1))
            s2 = {str(s).strip() for s in excluded_behind if str(s).strip()}
            excl_set |= s2
            diag["excluded_behind"] = int(len(s2))
            if excl_set:
                excluded.update(excl_set)
            diag["preflight"] = {
                "status": str(pre.get("status") or ""),
                "need_start_yyyymmdd": pre.get("need_start_yyyymmdd"),
                "need_end_yyyymmdd": pre.get("need_end_yyyymmdd"),
                "behind_count": pre.get("behind_count"),
                "insufficient_history": pre.get("insufficient_history"),
                "excluded_symbols_count": pre.get("excluded_symbols_count"),
                "max_insufficient_allowed": int(cfg.local_market_data_max_insufficient_history_symbols),
                "max_behind_allowed": int(cfg.local_market_data_max_behind_symbols),
                "degraded": bool(pre.get("degraded")),
            }
        except LocalMarketDataCoverageError as exc:
            diag["status"] = "error"
            diag["reason"] = "local_market_data_preflight_failed"
            diag["preflight_error"] = _dict_or_empty(getattr(exc, "diag", {"error": str(exc)}))
            return set(), diag
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
            diag["status"] = "error"
            diag["reason"] = f"local_market_data_preflight_error:{exc}"
            return set(), diag

    # 2) Tradability gate on as_of_date.
    not_tradable: list[str] = []
    for sym in candidates:
        if sym in excluded:
            continue
        try:
            df = cast(_DataManagerLike, data_manager).get_stock_data(
                symbol=str(sym),
                start_date=str(as_of_iso),
                end_date=str(as_of_iso),
            )
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
            df = None
        if df is None or getattr(df, "empty", True):
            not_tradable.append(str(sym))
            continue
        vol = _last_volume_or_none(df)
        if vol is not None and vol <= 0.0:
            not_tradable.append(str(sym))
    if not_tradable:
        excluded.update({str(s).strip() for s in not_tradable if str(s).strip()})
        diag["excluded_not_tradable_as_of"] = int(len(not_tradable))

    diag["excluded_total"] = int(len(excluded))
    diag["excluded_preview"] = sorted(list(excluded))[:10]
    diag["status"] = "success"
    return excluded, diag
