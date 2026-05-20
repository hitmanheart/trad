# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_portfolio_snapshot.py
# 文件: trading_plan_generation_service_portfolio_snapshot.py
# 职责: 交易计划组合快照构建实现下沉。

from __future__ import annotations

from typing import Any

ACCOUNT_POSITIONS_SCHEMA_VERSION = "account_positions_v1"


def _build_portfolio_snapshot(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    account_config: Any | None,
) -> tuple[dict[str, Any], dict[str, float], dict[str, Any]]:
    """Build a trading-plan portfolio snapshot.

    Returns:
    - portfolio_snapshot: {cash,total_value,positions(weights)}
    - shares_by_symbol: raw share quantities (if provided), used for executable order annotation
    - diagnostics: facts-only
    """
    import zservices.trading.trading_plan_generation_service as svc

    _get_unified_data_manager = svc._get_unified_data_manager
    _try_get_last_close_price = svc._try_get_last_close_price

    diag: dict[str, Any] = {
        "source": "default_empty",
        "positions_schema_version": ACCOUNT_POSITIONS_SCHEMA_VERSION,
        "positions_contract": {
            "account_config_positions": "dict_by_symbol_with_shares_and_optional_cost_price",
            "portfolio_snapshot_positions": "weight_by_symbol",
            "legacy_float_positions": "share_count_compat_only",
        },
        "positions_schema_detected": "missing",
        "dict_positions_count": 0,
        "legacy_float_positions_count": 0,
        "legacy_float_positions_symbols": [],
        "invalid_positions_count": 0,
        "invalid_positions_symbols": [],
    }
    total_value = float(cfg.total_value_default)
    cash = float(cfg.total_value_default)
    shares_by_symbol: dict[str, float] = {}
    cost_by_symbol: dict[str, float] = {}

    if isinstance(account_config, dict):
        diag["source"] = "account_config"
        try:
            total_value_raw = account_config.get("total_value")
            total_value = float(total_value if total_value_raw is None else total_value_raw)
        except (TypeError, ValueError, OverflowError):
            total_value = float(cfg.total_value_default)
        try:
            cash_raw = account_config.get("available_cash")
            if cash_raw is None:
                cash_raw = account_config.get("cash")
            cash = float(cash if cash_raw is None else cash_raw)
        except (TypeError, ValueError, OverflowError):
            cash = float(cfg.total_value_default)

        pos = account_config.get("positions")
        if isinstance(pos, dict):
            dict_positions_count = 0
            legacy_float_symbols: list[str] = []
            invalid_symbols: list[str] = []
            for sym, row in pos.items():
                if not sym:
                    continue
                sym_text = str(sym)
                if isinstance(row, dict):
                    dict_positions_count += 1
                    if "shares" in row:
                        try:
                            shares_by_symbol[sym_text] = float(row.get("shares") or 0.0)
                        except (TypeError, ValueError, OverflowError):
                            shares_by_symbol[sym_text] = 0.0
                    if "cost_price" in row:
                        try:
                            cost_by_symbol[sym_text] = float(row.get("cost_price") or 0.0)
                        except (TypeError, ValueError, OverflowError):
                            pass
                elif isinstance(row, (int, float)):
                    # Legacy compatibility only: bare numeric positions are share counts, not weights.
                    shares_by_symbol[sym_text] = float(row)
                    legacy_float_symbols.append(sym_text)
                else:
                    invalid_symbols.append(sym_text)
            diag["dict_positions_count"] = int(dict_positions_count)
            diag["legacy_float_positions_count"] = int(len(legacy_float_symbols))
            diag["legacy_float_positions_symbols"] = list(legacy_float_symbols[:20])
            diag["invalid_positions_count"] = int(len(invalid_symbols))
            diag["invalid_positions_symbols"] = list(invalid_symbols[:20])
            if dict_positions_count and legacy_float_symbols:
                diag["positions_schema_detected"] = "mixed_dict_and_legacy_float"
            elif dict_positions_count:
                diag["positions_schema_detected"] = ACCOUNT_POSITIONS_SCHEMA_VERSION
            elif legacy_float_symbols:
                diag["positions_schema_detected"] = "legacy_float_share_count"
            elif invalid_symbols:
                diag["positions_schema_detected"] = "invalid_positions"
            else:
                diag["positions_schema_detected"] = "empty"
        elif pos is not None:
            diag["positions_schema_detected"] = "invalid_positions_container"

    # Convert shares -> weights using local prices when possible (fallback to cost_price).
    positions: dict[str, float] = {}
    prices: dict[str, float] = {}
    try:
        dm = _get_unified_data_manager()
        dm_reason = "ok"
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        dm = None
        dm_reason = f"data_manager_load_error: {exc}"
    diag["data_manager"] = {"reason": dm_reason}

    for sym, shares in shares_by_symbol.items():
        try:
            qty = float(shares or 0.0)
        except (TypeError, ValueError, OverflowError):
            qty = 0.0
        if qty <= 0.0:
            continue
        price = _try_get_last_close_price(data_manager=dm, symbol=str(sym), as_of_date=str(as_of_date))
        if price is None or price <= 0.0:
            price = float(cost_by_symbol.get(sym, 0.0) or 0.0)
        if price <= 0.0:
            continue
        prices[str(sym)] = float(price)
        mv = float(qty) * float(price)
        if total_value > 0.0:
            positions[str(sym)] = float(mv) / float(total_value)

    portfolio_snapshot = {
        "cash": float(cash),
        "total_value": float(total_value),
        "positions": dict(positions),
        # facts-only: last close snapshot used for sizing/annotation
        "market_data": {sym: {"last_price": float(p), "close": float(p)} for sym, p in prices.items()},
    }
    diag["positions_symbol_count"] = int(len(positions))
    return portfolio_snapshot, shares_by_symbol, diag
