"""Stock selection service wrapper (Layer-2 选股，最小实现)."""

from __future__ import annotations

from typing import Any

import pandas as pd

from share.contracts.stock_selection_contracts import StockSelectionRequest, StockSelectionResult


def build_stock_selection_request(
    *,
    trader_type: str,
    as_of_date: str,
    risk_profile: str = "neutral",
    universe: list[str] | None = None,
    market_context: dict[str, Any] | None = None,
    symbol_config: dict[str, Any] | None = None,
    trace_id: str | None = None,
) -> StockSelectionRequest:
    return StockSelectionRequest(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        risk_profile=str(risk_profile),
        universe=[str(s) for s in list(universe or [])],
        market_context=dict(market_context) if market_context else None,
        symbol_config=dict(symbol_config) if symbol_config else None,
        trace_id=str(trace_id) if trace_id is not None else None,
    )


def run_stock_selection(
    selector: Any, request: StockSelectionRequest, market_data: Any
) -> StockSelectionResult:
    if selector is None:
        raise ValueError("selector is required")
    if request is None:
        raise ValueError("request is required")

    if hasattr(selector, "set_stock_pool"):
        selector.set_stock_pool(list(request.universe))

    # 允许 selector 感知 as_of_date（用于监督学习特征/标签对齐等，不改变接口契约）。
    if hasattr(selector, "set_as_of_date"):
        try:
            selector.set_as_of_date(str(request.as_of_date))
        except Exception:
            pass

    market_snapshot = coerce_market_snapshot_df(market_data)

    selected_symbols: list[str] = []
    if hasattr(selector, "select_stocks"):
        selected_symbols = (
            selector.select_stocks(market_snapshot, trader_type=str(request.trader_type))
            or []
        )

    # used_moe 必须反映“本次是否真的走 MoE 路径”，而不是仅配置开关。
    used_moe = bool(getattr(selector, "use_moe", False))
    hist = getattr(selector, "selection_history", None)
    if isinstance(hist, list) and hist:
        last = hist[-1]
        if isinstance(last, dict) and "used_moe" in last:
            used_moe = bool(last.get("used_moe", used_moe))

    # scores/diagnostics：优先取 selector 暴露的“最后一次选股快照”，用于回放与解释。
    scores: list[float] = []
    diagnostics: dict[str, Any] = {}
    last_payload: dict[str, Any] | None = None
    if hasattr(selector, "get_last_selection_payload"):
        try:
            last_payload = selector.get_last_selection_payload()
        except Exception:
            last_payload = None
    if last_payload is None and isinstance(hist, list) and hist and isinstance(hist[-1], dict):
        last_payload = hist[-1]
    if isinstance(last_payload, dict):
        raw_diag = last_payload.get("diagnostics")
        if isinstance(raw_diag, dict):
            diagnostics.update(raw_diag)
        raw_scores = last_payload.get("scores")
        raw_sel = last_payload.get("selections")
        if isinstance(raw_scores, list) and isinstance(raw_sel, list) and len(raw_scores) == len(raw_sel):
            score_map: dict[str, float] = {}
            ok = True
            for sym, sc in zip(raw_sel, raw_scores, strict=True):
                try:
                    score_map[str(sym)] = float(sc)
                except Exception:
                    ok = False
                    break
            if ok:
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
        used_moe=used_moe,
        trace_id=request.trace_id,
        diagnostics=diagnostics,
    )


def _as_market_snapshot_df(market_data: Any) -> pd.DataFrame:
    """把多种 market_data 形态统一为 DataFrame（index=symbol）。

    约束：不生成任何模拟/随机字段；缺数据则返回空 DataFrame（由上游决定 fail-fast/空态）。
    """
    if isinstance(market_data, pd.DataFrame):
        return market_data

    if isinstance(market_data, dict):
        rows: list[dict[str, Any]] = []
        for sym, df in market_data.items():
            symbol = str(sym).strip()
            if not symbol or not isinstance(df, pd.DataFrame) or df.empty:
                continue
            try:
                row = df.iloc[-1].to_dict()
            except Exception:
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
            except Exception:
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


def coerce_market_snapshot_df(market_data: Any) -> pd.DataFrame:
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
) -> tuple[list[str], dict[str, Any]]:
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
    diag: dict[str, Any] = {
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
        if sym not in market_snapshot.index:
            excluded[sym] = "missing_bar_as_of"
            continue
        try:
            row = market_snapshot.loc[sym]
        except Exception:
            excluded[sym] = "row_access_error"
            continue
        # If snapshot provides per-symbol bar_date, require it matches as_of_date.
        # This prevents stale bars (e.g., last available trade date < as_of_date) from being treated as tradable.
        try:
            if "bar_date" in cols:
                bd = row.get("bar_date") if hasattr(row, "get") else None
                bd_s = str(bd or "").strip()
                if bd_s and bd_s != str(as_of_date):
                    excluded[sym] = "stale_bar_date"
                    continue
        except Exception:
            # Defensive: if bar_date access fails, do not mass-exclude.
            pass
        try:
            vol = float(row.get("volume", 0.0) if hasattr(row, "get") else 0.0)
        except Exception:
            vol = 0.0
        if vol <= 0.0:
            excluded[sym] = "non_positive_volume"
            continue
        try:
            close = float(row.get("close", 0.0) if hasattr(row, "get") else 0.0)
        except Exception:
            close = 0.0
        if close <= 0.0:
            excluded[sym] = "non_positive_close"
            continue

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
    "build_stock_selection_request",
    "run_stock_selection",
    "coerce_market_snapshot_df",
    "filter_universe_tradable_as_of_snapshot",
]
