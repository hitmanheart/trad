"""Stock selection service wrapper (Layer-2 选股，最小实现)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, TypedDict, cast

import pandas as pd

from share.contracts.stock_selection_contracts import StockSelectionRequest, StockSelectionResult
from share.utils.json_mapping import as_json_dict as _json_dict
from share.utils.tradability_checks import check_tradability_from_snapshot

RECOVERABLE_STOCK_SELECTION_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
JsonDict = dict[str, object]

EXECUTION_SHORT_HISTORY_GATE_CONTRACT_VERSION = "execution_short_history_gate_v1"
EXECUTION_SHORT_HISTORY_GATE_FILL_POLICY = "rank_preserving_expand_v1"
EXECUTION_SHORT_HISTORY_GATE_FILL_MULTIPLIER = 3
EXECUTION_SHORT_HISTORY_GATE_MAX_SCAN = 1200


class ExecutionShortHistoryGatePolicy(TypedDict):
    contract_version: str
    enabled: bool
    calendar_lookback_days: int
    bounded_universe_max_size: int
    fill_policy: str
    fill_multiplier: int
    fill_max_scan: int


class _HistoryWindowClassifier(Protocol):
    def __call__(
        self,
        *,
        symbols: list[str],
        window_end: str,
        calendar_lookback_days: int,
    ) -> Mapping[str, object]: ...


def build_execution_short_history_gate_policy(
    *,
    enabled: bool,
    calendar_lookback_days: int,
) -> ExecutionShortHistoryGatePolicy:
    """Resolve the one formal/replay execution-history gate contract."""
    if isinstance(calendar_lookback_days, bool):
        raise ValueError("execution_short_history_gate_invalid_lookback_days")
    resolved_days = int(calendar_lookback_days)
    if resolved_days < 0:
        raise ValueError("execution_short_history_gate_invalid_lookback_days")
    return {
        "contract_version": EXECUTION_SHORT_HISTORY_GATE_CONTRACT_VERSION,
        "enabled": bool(enabled) and resolved_days > 0,
        "calendar_lookback_days": resolved_days,
        "bounded_universe_max_size": EXECUTION_SHORT_HISTORY_GATE_MAX_SCAN,
        "fill_policy": EXECUTION_SHORT_HISTORY_GATE_FILL_POLICY,
        "fill_multiplier": EXECUTION_SHORT_HISTORY_GATE_FILL_MULTIPLIER,
        "fill_max_scan": EXECUTION_SHORT_HISTORY_GATE_MAX_SCAN,
    }


def normalize_execution_short_history_gate_policy(
    policy: Mapping[str, object],
) -> ExecutionShortHistoryGatePolicy:
    """Reject stale or partly overridden gate policies before selection runs."""
    enabled = policy.get("enabled")
    lookback_days = policy.get("calendar_lookback_days")
    if not isinstance(enabled, bool):
        raise ValueError("execution_short_history_gate_invalid_enabled")
    if isinstance(lookback_days, bool) or not isinstance(lookback_days, int):
        raise ValueError("execution_short_history_gate_invalid_lookback_days")
    canonical = build_execution_short_history_gate_policy(
        enabled=enabled,
        calendar_lookback_days=lookback_days,
    )
    if dict(policy) != dict(canonical):
        raise ValueError("execution_short_history_gate_policy_mismatch")
    return canonical


def filter_execution_short_history_gate_universe(
    *,
    symbols: list[str],
    as_of_date: str,
    policy: Mapping[str, object],
    classify_history_window: _HistoryWindowClassifier | None,
) -> tuple[list[str], int, JsonDict]:
    """Apply the shared bounded-universe optimization without changing rank."""
    canonical = normalize_execution_short_history_gate_policy(policy)
    normalized = [str(symbol) for symbol in symbols if str(symbol)]
    enabled = bool(canonical["enabled"])
    max_size = int(canonical["bounded_universe_max_size"])
    if not enabled or not normalized or len(normalized) > max_size:
        return normalized, 0, {}
    if classify_history_window is None:
        raise ValueError("execution_short_history_gate_classifier_required")

    raw_diagnostics = classify_history_window(
        symbols=normalized,
        window_end=str(as_of_date),
        calendar_lookback_days=int(canonical["calendar_lookback_days"]),
    )
    diagnostics = {str(key): value for key, value in raw_diagnostics.items()}
    raw_excluded = diagnostics.get("excluded_symbols")
    excluded = {
        str(symbol)
        for symbol in raw_excluded
        if str(symbol)
    } if isinstance(raw_excluded, list) else set()
    kept = [symbol for symbol in normalized if symbol not in excluded]
    return kept, len(normalized) - len(kept), diagnostics


def apply_execution_short_history_gate_to_ranked_symbols(
    *,
    ranked_symbols: list[str],
    ranked_scores: list[float],
    top_k: int,
    as_of_date: str,
    policy: Mapping[str, object],
    classify_history_window: _HistoryWindowClassifier | None,
) -> tuple[list[str], list[float], JsonDict]:
    """Filter ranked symbols and refill TopK from deeper ranks under one contract."""
    canonical = normalize_execution_short_history_gate_policy(policy)
    fill_target = int(top_k)
    fill_multiplier = int(canonical["fill_multiplier"])
    fill_max_scan = int(canonical["fill_max_scan"])
    normalized_symbols = [str(symbol) for symbol in ranked_symbols if str(symbol)]
    fill_scanned = min(
        len(normalized_symbols),
        max(fill_target, fill_target * fill_multiplier),
    )
    fill_iterations = 0
    selected: list[str] = []
    scores: list[float] = []
    selected_diagnostics: JsonDict = {}
    excluded_selected: set[str] = set()

    if not bool(canonical["enabled"]) or not normalized_symbols:
        selected = normalized_symbols[:fill_target] if fill_target > 0 else []
        scores = [float(score) for score in ranked_scores[: len(selected)]]
    else:
        if classify_history_window is None:
            raise ValueError("execution_short_history_gate_classifier_required")
        while True:
            fill_iterations += 1
            candidate_symbols = normalized_symbols[:fill_scanned]
            candidate_scores = ranked_scores[: len(candidate_symbols)] if ranked_scores else []
            raw_diagnostics = classify_history_window(
                symbols=candidate_symbols,
                window_end=str(as_of_date),
                calendar_lookback_days=int(canonical["calendar_lookback_days"]),
            )
            selected_diagnostics = {
                str(key): value for key, value in raw_diagnostics.items()
            }
            raw_excluded = selected_diagnostics.get("excluded_symbols")
            excluded_selected = {
                str(symbol)
                for symbol in raw_excluded
                if str(symbol)
            } if isinstance(raw_excluded, list) else set()
            kept_symbols: list[str] = []
            kept_scores: list[float] = []
            for index, symbol in enumerate(candidate_symbols):
                if symbol in excluded_selected:
                    continue
                kept_symbols.append(symbol)
                if index < len(candidate_scores):
                    kept_scores.append(float(candidate_scores[index]))
            if fill_target <= 0:
                break
            if len(kept_symbols) >= fill_target:
                selected = kept_symbols[:fill_target]
                scores = kept_scores[:fill_target]
                break
            cap = min(len(normalized_symbols), fill_max_scan)
            if fill_scanned >= cap:
                selected = kept_symbols
                scores = kept_scores
                break
            fill_scanned = min(cap, max(fill_scanned * 2, fill_target))

    diagnostics: JsonDict = {
        **canonical,
        "calendar_lookback_days": (
            int(canonical["calendar_lookback_days"])
            if bool(canonical["enabled"])
            else 0
        ),
        "fill_target_top_k": fill_target,
        "fill_scanned": fill_scanned,
        "fill_iterations": fill_iterations,
        "fill_status": (
            "full" if fill_target > 0 and len(selected) >= fill_target else "shortfall"
        ),
        "selected": selected_diagnostics or None,
        "selected_excluded_short_history": sum(
            1
            for symbol in normalized_symbols[:fill_target]
            if symbol in excluded_selected
        ),
    }
    return selected, scores, diagnostics




class _StockSelectorLike(Protocol):
    lgbm_ranker_runtime_adapters: object | None
    selection_history: list[object]

    def set_stock_pool(self, stock_pool: list[str]) -> None: ...

    def set_as_of_date(self, as_of_date: str) -> None: ...

    def select_stocks(self, market_data: pd.DataFrame, trader_type: str = "stable") -> list[str] | None: ...

    def get_last_selection_payload(self) -> Mapping[str, object] | None: ...


def _as_selector_like(selector: object) -> _StockSelectorLike:
    return cast(_StockSelectorLike, selector)


def build_stock_selection_request(
    *,
    trader_type: str,
    as_of_date: str,
    risk_profile: str = "neutral",
    universe: list[str] | None = None,
    market_context: Mapping[str, object] | None = None,
    symbol_config: Mapping[str, object] | None = None,
    trace_id: str | None = None,
) -> StockSelectionRequest:
    return StockSelectionRequest(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        risk_profile=str(risk_profile),
        universe=[str(s) for s in list(universe or [])],
        market_context=_json_dict(market_context) if market_context else None,
        symbol_config=_json_dict(symbol_config) if symbol_config else None,
        trace_id=str(trace_id) if trace_id is not None else None,
    )


def run_stock_selection(
    selector: object, request: StockSelectionRequest, market_data: object
) -> StockSelectionResult:
    if selector is None:
        raise ValueError("selector is required")
    if request is None:
        raise ValueError("request is required")

    selector_like = _as_selector_like(selector)
    if hasattr(selector, "set_stock_pool"):
        selector_like.set_stock_pool(list(request.universe))

    # 允许 selector 感知 as_of_date（用于监督学习特征/标签对齐等，不改变接口契约）。
    if hasattr(selector, "set_as_of_date"):
        try:
            selector_like.set_as_of_date(str(request.as_of_date))
        except RECOVERABLE_STOCK_SELECTION_EXCEPTIONS:
            pass

    if getattr(selector_like, "lgbm_ranker_runtime_adapters", None) is None:
        try:
            from zservices.trading.lgbm_ranker_runtime_adapters import (
                create_zservices_lgbm_ranker_runtime_adapters,
            )

            selector_like.lgbm_ranker_runtime_adapters = create_zservices_lgbm_ranker_runtime_adapters()
        except RECOVERABLE_STOCK_SELECTION_EXCEPTIONS:
            pass

    market_snapshot = coerce_market_snapshot_df(market_data)

    selected_symbols: list[str] = []
    if hasattr(selector, "select_stocks"):
        selected_symbols = (
            selector_like.select_stocks(market_snapshot, trader_type=str(request.trader_type))
            or []
        )

    # used_moe 只保留给结果契约兼容；正式选股已不再暴露 use_moe 配置或状态开关。
    used_moe = False
    hist = getattr(selector_like, "selection_history", None)
    if isinstance(hist, list) and hist:
        last = hist[-1]
        if isinstance(last, dict) and "used_moe" in last:
            used_moe = bool(last.get("used_moe", used_moe))

    # scores/diagnostics：优先取 selector 暴露的“最后一次选股快照”，用于回放与解释。
    scores: list[float] = []
    ranked_symbols: list[str] = []
    ranked_scores: list[float] = []
    diagnostics: JsonDict = {}
    last_payload: Mapping[str, object] | None = None
    if hasattr(selector, "get_last_selection_payload"):
        try:
            last_payload = selector_like.get_last_selection_payload()
        except RECOVERABLE_STOCK_SELECTION_EXCEPTIONS:
            last_payload = None
    if last_payload is None and isinstance(hist, list) and hist and isinstance(hist[-1], dict):
        last_payload = _json_dict(hist[-1])
    if isinstance(last_payload, dict):
        raw_diag = last_payload.get("diagnostics")
        if isinstance(raw_diag, dict):
            diagnostics.update(_json_dict(raw_diag))
        raw_scores = last_payload.get("scores")
        raw_sel = last_payload.get("selections")
        if isinstance(raw_scores, list) and isinstance(raw_sel, list) and len(raw_scores) == len(raw_sel):
            # ``selections/scores`` are produced by one selector serving call.
            # Preserve this complete order separately; the scheduler applies
            # execution TopK later and must not overwrite the research trace.
            parsed_symbols: list[str] = []
            parsed_scores: list[float] = []
            score_map: dict[str, float] = {}
            ok = True
            for sym, sc in zip(raw_sel, raw_scores, strict=True):
                try:
                    symbol = str(sym).strip()
                    score = float(sc)
                    if not symbol:
                        raise ValueError("empty_symbol")
                    parsed_symbols.append(symbol)
                    parsed_scores.append(score)
                    score_map[symbol] = score
                except (TypeError, ValueError, OverflowError):
                    ok = False
                    break
            if ok:
                ranked_symbols = parsed_symbols
                ranked_scores = parsed_scores
                mapped: list[float] = []
                for sym in selected_symbols:
                    if str(sym) not in score_map:
                        ok = False
                        break
                    mapped.append(float(score_map[str(sym)]))
                if ok:
                    scores = mapped
    return StockSelectionResult(
        request=request,
        selected_symbols=[str(s) for s in selected_symbols],
        scores=scores,
        ranked_symbols=ranked_symbols,
        ranked_scores=ranked_scores,
        used_moe=used_moe,
        trace_id=request.trace_id,
        diagnostics=diagnostics,
    )


def _as_market_snapshot_df(market_data: object) -> pd.DataFrame:
    """把多种 market_data 形态统一为 DataFrame（index=symbol）。

    约束：不生成任何模拟/随机字段；缺数据则返回空 DataFrame（由上游决定 fail-fast/空态）。
    """
    if isinstance(market_data, pd.DataFrame):
        return market_data

    if isinstance(market_data, dict):
        rows: list[JsonDict] = []
        for sym, df in market_data.items():
            symbol = str(sym).strip()
            if not symbol or not isinstance(df, pd.DataFrame) or df.empty:
                continue
            try:
                row = {str(key): value for key, value in df.iloc[-1].to_dict().items()}
            except (IndexError, TypeError):
                continue
            # Facts-only: attach the latest bar date for tradability/staleness checks.
            # UnifiedDataManager typically returns per-symbol DataFrames indexed by trade_date.
            try:
                bar_date = None
                if "date" in df.columns:
                    bar_date = df["date"].iloc[-1]
                else:
                    bar_date = df.index[-1]
                ts = pd.to_datetime(bar_date, errors="coerce")
                if pd.notna(ts):
                    row["bar_date"] = ts.strftime("%Y-%m-%d")
            except (IndexError, TypeError, ValueError):
                pass
            row["symbol"] = symbol
            rows.append(row)

        if not rows:
            return pd.DataFrame()

        out = pd.DataFrame(rows)
        if "symbol" in out.columns:
            out["symbol"] = out["symbol"].astype(str)
            out = out.set_index("symbol")
        return out

    return pd.DataFrame()


def coerce_market_snapshot_df(market_data: object) -> pd.DataFrame:
    """Public wrapper: coerce market_data into a snapshot DataFrame (index=symbol).

    Notes:
    - facts-only: never fabricates rows/fields.
    - This wrapper exists so scheduler/job layer can reuse the exact coerce logic
      without importing a private helper.
    """
    return _as_market_snapshot_df(market_data)


def filter_universe_tradable_as_of_snapshot(
    *,
    as_of_date: str,
    universe: list[str],
    market_snapshot: pd.DataFrame,
    suspended: set[str] | None = None,
    stk_limit: dict[str, dict[str, float]] | None = None,
    side: str = "buy",
    price_field: str = "open",
) -> tuple[list[str], JsonDict]:
    """Filter out non-tradable symbols on as_of_date based on the local market snapshot.

    Definition (CN A-share, minimal, facts-only):
    - If the symbol is missing from snapshot -> not tradable (missing bar / data gap).
    - If snapshot volume <= 0 -> not tradable (suspended / non-trading).
    - If snapshot close <= 0 -> not tradable (invalid bar).

    Contract:
    - Never downloads; snapshot is already loaded upstream from local SSOT.
    - Does not fail-fast by itself; it returns a diagnostics dict for SSOT recording.
      Upstream may choose to fail-fast based on counts/ratios if needed.
    """
    uni = [str(s).strip() for s in (universe or []) if str(s).strip()]
    diag: JsonDict = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "universe_size": int(len(uni)),
        "kept": 0,
        "excluded_total": 0,
        "excluded_by_reason": {},
        "excluded_preview": [],
        "facts_only": True,
        "source": "zservices.trading.stock_selection_service",
    }

    if not isinstance(market_snapshot, pd.DataFrame) or market_snapshot.empty:
        diag["status"] = "skipped"
        diag["reason"] = "market_snapshot_empty"
        return uni, diag

    required_cols = {"volume", "close"}
    cols = set(str(c) for c in market_snapshot.columns)
    if not required_cols.issubset(cols):
        # Safety: if snapshot schema is unexpected, do not mass-exclude silently.
        diag["status"] = "skipped"
        diag["reason"] = f"market_snapshot_missing_columns:{sorted(required_cols - cols)}"
        return uni, diag

    excluded: dict[str, str] = {}
    for sym in uni:
        chk = check_tradability_from_snapshot(
            symbol=sym,
            as_of_date=str(as_of_date),
            market_snapshot=market_snapshot,
            suspended=suspended,
            stk_limit=stk_limit,
            side="sell" if str(side).lower() == "sell" else "buy",
            price_field=str(price_field or "open"),
            require_bar_date_match=True,
        )
        if not chk.is_tradable:
            # 仅记录首个 reason 作为主原因（其余原因仍可通过 details/reasons 落盘复现）。
            excluded[sym] = str(chk.reasons[0] if chk.reasons else "not_tradable")

    kept = [s for s in uni if s not in excluded]
    counts: dict[str, int] = {}
    for r in excluded.values():
        counts[str(r)] = counts.get(str(r), 0) + 1

    diag["status"] = "success"
    diag["kept"] = int(len(kept))
    diag["excluded_total"] = int(len(excluded))
    diag["excluded_by_reason"] = dict(counts)
    diag["excluded_preview"] = list(sorted(list(excluded.keys()))[:20])
    return kept, diag


__all__ = [
    "EXECUTION_SHORT_HISTORY_GATE_CONTRACT_VERSION",
    "EXECUTION_SHORT_HISTORY_GATE_FILL_MULTIPLIER",
    "EXECUTION_SHORT_HISTORY_GATE_FILL_POLICY",
    "EXECUTION_SHORT_HISTORY_GATE_MAX_SCAN",
    "ExecutionShortHistoryGatePolicy",
    "apply_execution_short_history_gate_to_ranked_symbols",
    "build_execution_short_history_gate_policy",
    "build_stock_selection_request",
    "run_stock_selection",
    "coerce_market_snapshot_df",
    "filter_execution_short_history_gate_universe",
    "filter_universe_tradable_as_of_snapshot",
    "normalize_execution_short_history_gate_policy",
]
