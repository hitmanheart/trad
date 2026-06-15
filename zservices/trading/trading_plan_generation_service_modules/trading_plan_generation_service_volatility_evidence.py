# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_volatility_evidence.py
# 文件: trading_plan_generation_service_volatility_evidence.py
# 职责: 本地 OHLCV 波动率证据计算（facts-only）实现下沉。

from __future__ import annotations

from typing import Any

import pandas as pd


def _estimate_trading_days_per_year(*, as_of_date: str) -> tuple[int | None, dict[str, Any]]:
    """Estimate trading days per year from local trading calendar SSOT.

    This is used for annualizing daily volatility without hardcoding 252.
    """
    import zservices.trading.trading_plan_generation_service as svc

    _date_minus_days = getattr(svc, "_date_minus_days")

    diag: dict[str, Any] = {"status": "skipped", "as_of_date": str(as_of_date)}
    try:
        from zservices.trading.calendar_service import get_calendar_service

        calendar_service = get_calendar_service()
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        diag["reason"] = f"calendar_service_load_error: {exc}"
        return None, diag

    start_date = _date_minus_days(str(as_of_date), days=365)
    diag["start_date"] = str(start_date)
    try:
        res = calendar_service.get_trading_days(start_date=str(start_date), end_date=str(as_of_date))
        days = list(getattr(res, "trading_days", []) or [])
        if not days:
            diag["reason"] = str(getattr(res, "error_message", None) or "no_trading_days")
            diag["source"] = getattr(getattr(res, "source", None), "value", None)
            return None, diag
        diag["status"] = "success"
        diag["count"] = int(len(days))
        diag["source"] = getattr(getattr(res, "source", None), "value", None)
        return int(len(days)), diag
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        diag["reason"] = f"calendar_query_error: {exc}"
        return None, diag




def _compute_local_volatility_evidence(
    *,
    data_manager: Any | None,
    symbols: list[str],
    as_of_date: str,
    lookback_days: int,
    min_return_obs: int = 20,
) -> dict[str, Any]:
    """Compute realized volatility evidence from local OHLCV (local SSOT only).

    Output is facts/evidence only. It must be deterministic and must not pull remote data.
    """
    import zservices.trading.trading_plan_generation_service as svc

    _dedup_keep_order = getattr(svc, "_dedup_keep_order")
    _date_minus_days = getattr(svc, "_date_minus_days")
    _estimate_trading_days_per_year = getattr(svc, "_estimate_trading_days_per_year")
    _try_load_local_ohlcv = getattr(svc, "_try_load_local_ohlcv")
    _try_extract_df_max_date_yyyymmdd = getattr(svc, "_try_extract_df_max_date_yyyymmdd")

    out: dict[str, Any] = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "lookback_days": int(lookback_days),
        "min_return_obs": int(min_return_obs),
    }
    if data_manager is None:
        out["reason"] = "data_manager_missing"
        return out

    syms = _dedup_keep_order([str(s) for s in (symbols or []) if str(s)])
    out["symbol_count"] = int(len(syms))
    if not syms:
        out["reason"] = "no_symbols"
        return out

    start_date = _date_minus_days(str(as_of_date), days=int(lookback_days))
    out["start_date"] = str(start_date)
    out["end_date"] = str(as_of_date)

    tdpy, tdpy_diag = _estimate_trading_days_per_year(as_of_date=str(as_of_date))
    out["annualization"] = dict(tdpy_diag)
    if tdpy is None or tdpy <= 0:
        out["status"] = "blocked"
        out["reason"] = "annualization_trading_days_missing"
        out["annualization"] = dict(out["annualization"])
        out["annualization"]["status"] = "blocked_missing_annualization"
        return out

    ann_sqrt = float(tdpy) ** 0.5

    vol_by_symbol: dict[str, float] = {}
    daily_by_symbol: dict[str, float] = {}
    obs_by_symbol: dict[str, int] = {}
    max_date_by_symbol: dict[str, str] = {}
    missing_symbols: list[str] = []
    insufficient_symbols: list[str] = []

    for sym in syms:
        df = _try_load_local_ohlcv(
            data_manager=data_manager,
            symbol=str(sym),
            start_date=str(start_date),
            end_date=str(as_of_date),
        )
        mx = _try_extract_df_max_date_yyyymmdd(df)
        if mx is not None:
            max_date_by_symbol[str(sym)] = str(mx)
        if df is None or getattr(df, "empty", True):
            missing_symbols.append(str(sym))
            continue
        if "close" not in getattr(df, "columns", []):
            missing_symbols.append(str(sym))
            continue

        try:
            close = pd.to_numeric(df["close"], errors="coerce").astype("float64")
            rets = close.pct_change().dropna()
            rets = rets[rets.replace([float("inf"), float("-inf")], pd.NA).notna()]
            n = int(len(rets))
            obs_by_symbol[str(sym)] = n
            if n < int(min_return_obs):
                insufficient_symbols.append(str(sym))
                continue
            daily_vol = float(rets.std(ddof=0))
            if not (daily_vol > 0.0):
                insufficient_symbols.append(str(sym))
                continue
            ann_vol = float(daily_vol) * float(ann_sqrt)
            daily_by_symbol[str(sym)] = float(daily_vol)
            vol_by_symbol[str(sym)] = float(ann_vol)
        except (TypeError, ValueError, AttributeError):
            insufficient_symbols.append(str(sym))
            continue

    out["status"] = "success"
    out["annualized_volatility_by_symbol"] = dict(vol_by_symbol)
    out["daily_volatility_by_symbol"] = dict(daily_by_symbol)
    out["return_obs_by_symbol"] = dict(obs_by_symbol)
    out["max_date_by_symbol"] = dict(max_date_by_symbol)
    out["missing_symbols"] = list(missing_symbols)
    out["insufficient_symbols"] = list(insufficient_symbols)
    out["missing_count"] = int(len(missing_symbols))
    out["insufficient_count"] = int(len(insufficient_symbols))
    out["covered_count"] = int(len(vol_by_symbol))
    return out
