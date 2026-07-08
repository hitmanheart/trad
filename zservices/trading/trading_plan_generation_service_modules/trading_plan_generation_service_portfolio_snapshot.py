# 路径: zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_portfolio_snapshot.py
# 文件: trading_plan_generation_service_portfolio_snapshot.py
# 职责: 交易计划组合快照构建实现下沉。

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

ACCOUNT_POSITIONS_SCHEMA_VERSION = "account_positions_v1"
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _safe_float(value: object, default: float = 0.0) -> float:
    if value is None:
        return float(default)
    if not isinstance(value, (str, int, float)):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return dict(cast(JsonDict, value))


def _list_or_empty(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _load_json_dict(path: str) -> JsonDict | None:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None
    return _dict_or_empty(payload) if isinstance(payload, dict) else None


def _collect_purchase_lots_from_position_row(row: JsonDict) -> JsonRows:
    out: JsonRows = []
    for lot in _list_or_empty(row.get("purchase_lots")):
        if not isinstance(lot, dict):
            continue
        out.append(_dict_or_empty(lot))
    for seat_row in _list_or_empty(row.get("seat_holdings")):
        if not isinstance(seat_row, dict):
            continue
        seat_payload = _dict_or_empty(seat_row)
        for lot in _list_or_empty(seat_payload.get("purchase_lots")):
            if not isinstance(lot, dict):
                continue
            out.append(_dict_or_empty(lot))
    return out


def _build_portfolio_snapshot(
    *,
    cfg: TradingPlanGenerationConfig,
    as_of_date: str,
    account_config: object | None,
) -> tuple[JsonDict, dict[str, float], JsonDict]:
    """Build a trading-plan portfolio snapshot.

    Returns:
    - portfolio_snapshot: {cash,total_value,positions(weights)}
    - shares_by_symbol: raw share quantities (if provided), used for executable order annotation
    - diagnostics: facts-only
    """
    import zservices.trading.trading_plan_generation_service as svc

    get_unified_data_manager = cast(Callable[[], object], svc.get_unified_data_manager)
    try_get_last_close_price = cast(
        Callable[..., float | None],
        svc.try_get_last_close_price,
    )

    diag: JsonDict = {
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
    position_details_by_symbol: dict[str, JsonDict] = {}

    if isinstance(account_config, dict):
        account_payload = _dict_or_empty(account_config)
        diag["source"] = "account_config"
        try:
            total_value_raw = account_payload.get("total_value")
            total_value = _safe_float(total_value_raw, total_value)
        except (TypeError, ValueError, OverflowError):
            total_value = float(cfg.total_value_default)
        try:
            cash_raw = account_payload.get("available_cash")
            if cash_raw is None:
                cash_raw = account_payload.get("cash")
            cash = _safe_float(cash_raw, cash)
        except (TypeError, ValueError, OverflowError):
            cash = float(cfg.total_value_default)

        pos = account_payload.get("positions")
        if isinstance(pos, dict):
            dict_positions_count = 0
            legacy_float_symbols: list[str] = []
            invalid_symbols: list[str] = []
            for sym, row in pos.items():
                if not sym:
                    continue
                sym_text = str(sym)
                if isinstance(row, dict):
                    row_payload = _dict_or_empty(row)
                    dict_positions_count += 1
                    if "shares" in row_payload:
                        try:
                            shares_by_symbol[sym_text] = _safe_float(row_payload.get("shares"), 0.0)
                        except (TypeError, ValueError, OverflowError):
                            shares_by_symbol[sym_text] = 0.0
                    if "cost_price" in row_payload:
                        try:
                            cost_by_symbol[sym_text] = _safe_float(row_payload.get("cost_price"), 0.0)
                        except (TypeError, ValueError, OverflowError):
                            pass
                    purchase_lots = _collect_purchase_lots_from_position_row(row_payload)
                    if purchase_lots:
                        position_details_by_symbol[sym_text] = {
                            "shares": float(_safe_float(row_payload.get("shares"), 0.0)),
                            "cost_price": float(_safe_float(row_payload.get("cost_price"), 0.0)),
                            "purchase_lots": list(purchase_lots),
                        }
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

        seat_ledger_meta = _dict_or_empty(account_payload.get("seat_ledger"))
        seat_ledger_path = str(seat_ledger_meta.get("path") or "").strip()
        seat_ledger_payload = _load_json_dict(seat_ledger_path) if seat_ledger_path else None
        seats = _dict_or_empty(_dict_or_empty(seat_ledger_payload).get("seats"))
        seat_ledger_purchase_lot_symbols: list[str] = []
        for seat_row in seats.values():
            seat_positions = _dict_or_empty(_dict_or_empty(seat_row).get("positions"))
            for sym, row in seat_positions.items():
                if not isinstance(row, dict):
                    continue
                purchase_lots = _collect_purchase_lots_from_position_row(row)
                if not purchase_lots:
                    continue
                sym_text = str(sym or "").strip()
                if not sym_text:
                    continue
                seat_ledger_purchase_lot_symbols.append(sym_text)
                detail = position_details_by_symbol.setdefault(sym_text, {})
                if "shares" not in detail and "shares_total" in row:
                    detail["shares"] = float(_safe_float(row.get("shares_total"), 0.0))
                if "cost_price" not in detail and "avg_cost" in row:
                    detail["cost_price"] = float(_safe_float(row.get("avg_cost"), 0.0))
                detail["purchase_lots"] = list(purchase_lots)
        diag["purchase_lot_symbols_from_positions"] = sorted(position_details_by_symbol.keys())
        diag["purchase_lot_symbols_from_seat_ledger"] = sorted(set(seat_ledger_purchase_lot_symbols))

    # Convert shares -> weights using local prices when possible (fallback to cost_price).
    positions: dict[str, float] = {}
    prices: dict[str, float] = {}
    try:
        dm = get_unified_data_manager()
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
        price = try_get_last_close_price(data_manager=dm, symbol=str(sym), as_of_date=str(as_of_date))
        if price is None or price <= 0.0:
            price = float(cost_by_symbol.get(sym, 0.0) or 0.0)
        if price <= 0.0:
            continue
        prices[str(sym)] = float(price)
        mv = float(qty) * float(price)
        if total_value > 0.0:
            positions[str(sym)] = float(mv) / float(total_value)

    portfolio_snapshot: JsonDict = {
        "cash": float(cash),
        "total_value": float(total_value),
        "positions": dict(positions),
        # facts-only: last close snapshot used for sizing/annotation
        "market_data": {sym: {"last_price": float(p), "close": float(p)} for sym, p in prices.items()},
        "position_details": dict(position_details_by_symbol),
    }
    diag["positions_symbol_count"] = int(len(positions))
    diag["position_details_symbol_count"] = int(len(position_details_by_symbol))
    return portfolio_snapshot, shares_by_symbol, diag
