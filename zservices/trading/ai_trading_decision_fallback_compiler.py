"""
文件路径：zservices/trading/ai_trading_decision_fallback_compiler.py
文件名：ai_trading_decision_fallback_compiler.py
文件职责：将四席 F_RAW 目标确定性编译为统一 A 账户 fallback payload。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import replace

from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    build_executable_orders_from_signals,
)

JsonDict = dict[str, object]

AI_TRADING_DECISION_FALLBACK_COMPILER_VERSION = (
    "f_raw_unified_a_account_projection_v2"
)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _finite_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _sum_positive_order_values(
    orders: Sequence[Mapping[str, object]],
    *,
    error_code: str,
) -> float:
    total = 0.0
    for index, order in enumerate(orders):
        value = _finite_float(order.get("value"))
        if value is None or value <= 0.0:
            raise ValueError(f"{error_code}:{index}")
        total += value
    return float(total)


def _account_shares(account_config: Mapping[str, object]) -> dict[str, float]:
    shares: dict[str, float] = {}
    for symbol, value in _dict_or_empty(account_config.get("positions")).items():
        quantity = _finite_float(_dict_or_empty(value).get("shares"))
        if quantity is not None and quantity > 0.0:
            shares[str(symbol)] = quantity
    return shares


def _account_order_builder_snapshot(
    account_config: Mapping[str, object],
) -> JsonDict:
    total_value = max(0.0, _finite_float(account_config.get("total_value")) or 0.0)
    cash = max(0.0, _finite_float(account_config.get("cash")) or 0.0)
    return {
        "facts_only": True,
        "read_only": True,
        "as_of_date": str(account_config.get("as_of_date") or ""),
        "seats": {
            "A": {
                "owner_trader": "A",
                "status": "active",
                "cash": cash,
                "deployable_cash": cash,
                "reserved_cash": 0.0,
                "approved_buying_power": cash,
                "feature_snapshot": {"total_capital_estimate": total_value},
            }
        },
    }


def compile_f_raw_unified_a_fallback_payloads(
    *,
    payloads: Mapping[str, Mapping[str, object]],
    traders: Sequence[str],
    as_of_date: str,
    account_config: Mapping[str, object],
    generation_config: TradingPlanGenerationConfig,
    max_position_account: float,
    gross_exposure_account: float,
) -> dict[str, JsonDict]:
    """Compile F_RAW source signals once against the unified A account."""
    compiled = {name: dict(payload) for name, payload in payloads.items()}
    unified_signals: dict[str, JsonDict] = {}
    for trader in traders:
        filename = f"trading_plan_{trader}.json"
        payload = compiled.get(filename)
        if payload is None:
            raise ValueError(f"a_fallback_trader_plan_invalid:{trader}")
        diagnostics = _dict_or_empty(payload.get("diagnostics"))
        serving = _dict_or_empty(
            _dict_or_empty(diagnostics.get("trader")).get("rl_serving_summary")
        )
        rows = serving.get("policy_raw_target_rows")
        active_raw = serving.get("active_symbols")
        if not isinstance(rows, list) or not isinstance(active_raw, list):
            raise ValueError(f"a_fallback_raw_targets_missing:{trader}")
        active_symbols = {str(symbol).strip() for symbol in active_raw if str(symbol).strip()}
        source_signals: list[JsonDict] = []
        for raw_row in rows:
            row = _dict_or_empty(raw_row)
            symbol = str(row.get("symbol") or "").strip()
            target = _finite_float(row.get("rl_target_position_seat_local"))
            if not symbol or target is None or not 0.0 <= target <= 1.0:
                raise ValueError(f"a_fallback_raw_target_invalid:{trader}")
            source_signals.append(
                {
                    **row,
                    "symbol": symbol,
                    "target_position": target,
                    "target_position_seat_local": target,
                    "target_position_semantic": "f_raw_source_signal_for_attribution_only_v1",
                    "owner_trader": trader,
                    "seat_id": trader,
                    "policy_scope": "source_signal",
                }
            )
            existing = unified_signals.get(symbol)
            existing_target = (
                _finite_float(existing.get("target_position_account"))
                if existing is not None
                else None
            )
            if existing is None or target > float(existing_target or 0.0):
                unified_signals[symbol] = {
                    "symbol": symbol,
                    "target_position": target,
                    "target_position_account": target,
                    "target_position_semantic": "f_raw_unified_a_account_target_v1",
                    "owner_trader": "A",
                    "seat_id": "A",
                    "policy_scope": "global",
                    "execution_scope": "unified_a_account",
                    "source_traders": [trader],
                }
            elif target == float(existing_target or 0.0):
                sources = existing.setdefault("source_traders", [])
                if isinstance(sources, list) and trader not in sources:
                    sources.append(trader)
        source_symbols = [str(row.get("symbol") or "") for row in source_signals]
        if len(source_symbols) != len(set(source_symbols)) or set(source_symbols) != active_symbols:
            raise ValueError(f"a_fallback_raw_targets_incomplete:{trader}")
        trader_plan = _dict_or_empty(payload.get("trading_plan"))
        trader_plan.update(
            {"orders": [], "status": "source_signals_only", "source": "f_raw_source_signals_v1"}
        )
        payload["trading_plan"] = trader_plan
        payload["signals"] = source_signals
        diagnostics["a_fallback_order_adapter"] = {
            "status": "ok",
            "execution_role": "source_attribution_only",
        }
        payload["diagnostics"] = diagnostics

    max_position = max(0.0, min(1.0, float(max_position_account)))
    for signal in unified_signals.values():
        target = _finite_float(signal.get("target_position_account")) or 0.0
        capped = min(max_position, max(0.0, target))
        signal["target_position"] = capped
        signal["target_position_account"] = capped
    account_shares = _account_shares(account_config)
    for symbol in account_shares:
        unified_signals.setdefault(
            symbol,
            {
                "symbol": symbol,
                "target_position": 0.0,
                "target_position_account": 0.0,
                "target_position_semantic": "f_raw_unified_a_account_target_v1",
                "owner_trader": "A",
                "seat_id": "A",
                "policy_scope": "global",
                "execution_scope": "unified_a_account",
                "source_traders": [],
            },
        )
    positive = [
        signal
        for signal in unified_signals.values()
        if (_finite_float(signal.get("target_position_account")) or 0.0) > 0.0
    ]
    gross = sum(_finite_float(row.get("target_position_account")) or 0.0 for row in positive)
    gross_cap = max(0.0, min(1.0, float(gross_exposure_account)))
    if gross > gross_cap and gross > 0.0:
        scale = gross_cap / gross
        for signal in positive:
            target = _finite_float(signal.get("target_position_account")) or 0.0
            signal["target_position"] = target * scale
            signal["target_position_account"] = target * scale

    orders, order_diagnostics = build_executable_orders_from_signals(
        as_of_date=as_of_date,
        cfg=replace(
            generation_config,
            max_position_size=1.0,
            max_orders_per_trader=max(16, int(generation_config.max_orders_per_trader)),
            max_orders_per_trader_cap=max(16, int(generation_config.max_orders_per_trader_cap)),
            rebalance_scheduler_mode_requested_override="off",
            rebalance_scheduler_apply_mode_requested_override="shadow",
        ),
        portfolio={"total_value": account_config.get("total_value"), "cash": account_config.get("cash")},
        shares_by_symbol=account_shares,
        signals=unified_signals,
        seat_state_snapshot=_account_order_builder_snapshot(account_config),
        risk_hard_limits=None,
        enable_rebalance=False,
    )
    final = compiled.get("trading_plan_final.json")
    if final is None:
        raise ValueError("a_fallback_final_plan_invalid")
    final_plan = _dict_or_empty(final.get("trading_plan"))
    final_plan.update(
        {
            "orders": orders,
            # fallback 也必须报告 A 编译订单金额；F 源 total_value 不能冒充 A 订单事实。
            "total_value": _sum_positive_order_values(
                orders,
                error_code="fallback_a_order_value_invalid",
            ),
            "status": "success" if orders else "no_orders",
            "source": "f_raw_unified_a_account_projection_v1",
        }
    )
    final["trading_plan"] = final_plan
    # A fallback may contain deterministically compiled RAW orders for audit
    # and continuity analysis, but it is never an executable A decision. Keep
    # that boundary explicit on the artifact itself; selection receipts remain
    # the authoritative execution gate.
    final["execution_allowed"] = False
    final["alpha_eligible"] = False
    final["signals"] = sorted(unified_signals.values(), key=lambda row: str(row.get("symbol") or ""))
    diagnostics = _dict_or_empty(final.get("diagnostics"))
    diagnostics["a_fallback_order_adapter"] = {
        "status": "ok",
        "order_builder": "build_executable_orders_from_signals",
        "execution_scope": "unified_a_account",
        "source_trader_plan_count": len(traders),
        "order_count": len(orders),
        "order_diagnostics": dict(order_diagnostics),
    }
    final["diagnostics"] = diagnostics
    return compiled


__all__ = [
    "AI_TRADING_DECISION_FALLBACK_COMPILER_VERSION",
    "compile_f_raw_unified_a_fallback_payloads",
]
