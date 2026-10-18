"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_view_models.py
文件名：trading_plan_page_view_models.py
文件职责：
- TradingPlanPage 的 UI 展示模型构造（把 raw SSOT plan 包装成 view dict）；
- 从 zui/pages/trading_plan_page.py 拆分，保持行为不变，降低主文件体积。
"""

from __future__ import annotations

import math
from datetime import date
from typing import SupportsFloat, SupportsIndex

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

_CONFIDENCE_LEVEL_LABELS = {
    "low": ("低置信度", "低"),
    "medium": ("中置信度", "中"),
    "high": ("高置信度", "高"),
    "unknown": ("未知", "未知"),
}


def normalize_confidence(value: object) -> float | None:
    """将 UI 置信度收窄到有限的 [0, 1] 数值。"""
    if value is None or isinstance(value, bool):
        return None
    parsed = _to_float(value)
    if parsed is None or not math.isfinite(parsed) or not 0.0 <= parsed <= 1.0:
        return None
    return float(parsed)


def classify_confidence(value: object) -> str:
    normalized = normalize_confidence(value)
    if normalized is None:
        return "unknown"
    if normalized < 0.50:
        return "low"
    if normalized < 0.70:
        return "medium"
    return "high"


def format_confidence(value: object) -> str:
    normalized = normalize_confidence(value)
    return f"{normalized:.3f}" if normalized is not None else "未知"


def build_signal_confidence_view(signal: JsonDict) -> JsonDict:
    """构造只读置信度展示字段；已有但非法的 confidence 不回退。"""
    has_confidence = "confidence" in signal
    raw_confidence = signal.get("confidence")
    source = "confidence"
    candidate = raw_confidence
    if not has_confidence:
        candidate = signal.get("signal_strength")
        source = "signal_strength_fallback"

    normalized = normalize_confidence(candidate)
    if normalized is None:
        source = "unknown"
    level = classify_confidence(normalized)
    level_label, level_short = _CONFIDENCE_LEVEL_LABELS[level]
    return {
        "confidence": normalized,
        "confidence_raw": raw_confidence if has_confidence else None,
        "confidence_raw_status": "present" if has_confidence else "missing",
        "confidence_source": source,
        "confidence_level": level,
        "confidence_level_label": level_label,
        "confidence_level_short": level_short,
        "confidence_text": format_confidence(normalized),
    }


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    narrowed: dict[str, object] = {}
    for key, item in value.items():
        if isinstance(key, str):
            narrowed[key] = item
    return narrowed


def _list_or_empty(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    return list(value)


def _dict_rows_or_empty(value: object) -> JsonRows:
    return [_dict_or_empty(item) for item in _list_or_empty(value) if isinstance(item, dict)]


def _build_portfolio_view_from_raw_plan(raw_plan: JsonDict) -> JsonDict:
    """从正式落盘计划里提取可展示的账户事实。"""
    portfolio = _dict_or_empty(raw_plan.get("portfolio"))
    diagnostics = _dict_or_empty(raw_plan.get("diagnostics"))
    team_budget = _dict_or_empty(diagnostics.get("team_seat_budget"))
    budget_inputs = _dict_or_empty(team_budget.get("inputs"))

    total_value = portfolio.get("total_value")
    if total_value is None:
        total_value = budget_inputs.get("total_value")

    available_cash = portfolio.get("available_cash")
    if available_cash is None:
        available_cash = budget_inputs.get("available_cash")
    if available_cash is None:
        available_cash = portfolio.get("cash")

    total_value_f = _to_float(total_value)
    available_cash_f = _to_float(available_cash)

    position_value_f = None
    if total_value_f is not None and available_cash_f is not None:
        position_value_f = float(max(total_value_f - available_cash_f, 0.0))

    current_position_ratio_f = None
    if total_value_f is not None and total_value_f > 0.0 and position_value_f is not None:
        current_position_ratio_f = float(position_value_f / total_value_f)

    snapshot_available = bool(total_value_f is not None and available_cash_f is not None and str(portfolio.get("source") or budget_inputs.get("account_source") or "").strip())

    return {
        "total_value": total_value_f,
        "available_cash": available_cash_f,
        "cash": available_cash_f,
        "position_value": position_value_f,
        "current_position_ratio": current_position_ratio_f,
        "_snapshot_available": snapshot_available,
        "_snapshot_status": "ok" if snapshot_available else "missing",
        "source": str(portfolio.get("source") or budget_inputs.get("account_source") or "raw_plan(portfolio)"),
    }


def _is_current_review_snapshot(snapshot: JsonDict | None, *, as_of_date: str) -> bool:
    if snapshot is None or snapshot.get("status") != "ok" or snapshot.get("as_of_date") != as_of_date:
        return False
    try:
        return date.fromisoformat(as_of_date).isoformat() == as_of_date
    except ValueError:
        return False


def _build_view_plan_from_raw_plan(
    *,
    as_of_date: str,
    raw_plan: JsonDict,
    plan_path: str | None,
) -> JsonDict:
    """将 production 落盘计划（正式入口或历史兼容文件）包装成 UI 展示模型。"""
    import zui.pages.trading_plan_page as page

    diagnostics = _dict_or_empty(raw_plan.get("diagnostics"))
    plan_metadata = _dict_or_empty(raw_plan.get("plan_metadata"))
    generated_at = str(plan_metadata.get("generated_at") or raw_plan.get("generated_at") or raw_plan.get("created_at") or "").strip() or "生成时间缺失"
    review_memory = page._load_review_memory_snapshot(as_of_date=str(as_of_date))
    strategy_quality = page._load_strategy_quality_snapshot(as_of_date=str(as_of_date))
    current_memory = review_memory if _is_current_review_snapshot(review_memory, as_of_date=as_of_date) else None
    current_quality = strategy_quality if _is_current_review_snapshot(strategy_quality, as_of_date=as_of_date) else None
    display_date = page._resolve_next_trading_day_for_display(str(as_of_date))
    return {
        "date": str(as_of_date),
        "display_date": str(display_date or as_of_date),
        "source_as_of_date": str(as_of_date),
        "generated_at": generated_at,
        "market_env": page._market_env_display_from_diagnostics(diagnostics),
        "trading_policy": page._trading_policy_display_from_diagnostics(diagnostics),
        "local_market_data_preflight": page._local_market_data_preflight_display_from_diagnostics(diagnostics),
        "portfolio": _build_portfolio_view_from_raw_plan(raw_plan),
        "trading_plan": raw_plan.get("trading_plan") or {},
        "signals": raw_plan.get("signals") or [],
        "diagnostics": diagnostics,
        "active_experience_warnings": (_list_or_empty(current_memory.get("active_experience_warnings"))[:3] if current_memory is not None else []),
        "review_memory_summary": (_dict_or_empty(current_memory.get("summary")) if current_memory is not None else {}),
        "strategy_quality": current_quality if current_quality is not None else {},
        "_source": {
            "plan_path": str(plan_path or ""),
            "plan_metadata": plan_metadata,
            "review_memory_path": str(review_memory.get("_snapshot_path") or "") if isinstance(review_memory, dict) else "",
            "strategy_quality_path": str(strategy_quality.get("_snapshot_path") or "") if isinstance(strategy_quality, dict) else "",
        },
    }


def _to_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, (str, bytes, bytearray)):
            return float(value)
        if isinstance(value, SupportsFloat):
            return float(value)
        if isinstance(value, SupportsIndex):
            return float(value)
        return None
    except (TypeError, ValueError, OverflowError):
        return None


def _build_trader_raw_plan_compare_view(full_plan: JsonDict) -> JsonDict:
    """构造交易计划页“两层计划”只读对照视图。"""
    import zui.pages.trading_plan_page as page

    signals = _dict_rows_or_empty(full_plan.get("signals"))
    trading_plan = _dict_or_empty(full_plan.get("trading_plan"))
    portfolio = _dict_or_empty(full_plan.get("portfolio"))

    total_value = _to_float(portfolio.get("total_value"))
    if total_value is None or total_value <= 0.0:
        total_value = 100000.0

    raw_rows: JsonRows = []
    raw_target_gross = 0.0
    raw_symbol_count = 0
    trader_target_map: dict[str, float] = {}
    trader_symbol_count_map: dict[str, int] = {}
    trader_label_map = {
        "stable": "稳健席位",
        "trend": "趋势席位",
        "opportunistic": "机会席位",
        "explorer": "探索席位",
    }

    def _label_trader(value: object) -> str:
        key = str(value or "").strip()
        return trader_label_map.get(key, key or "unknown")

    def _humanize_override_reason(value: object) -> str:
        reason = str(value or "").strip()
        if not reason:
            return ""
        human_counts, _ = page._humanize_override_reason_counts({reason: 1})
        if human_counts:
            return next(iter(human_counts.keys()))
        return reason

    for row in signals:
        raw_target = _to_float(row.get("local_intended_target_position_before_position_sizing"))
        if raw_target is None:
            raw_target = _to_float(row.get("policy_original_target_position"))
        if raw_target is None:
            continue
        if raw_target <= 0.0:
            continue

        symbol = str(row.get("symbol") or "").strip()
        owner_trader = str(row.get("owner_trader") or "unknown").strip() or "unknown"
        source_traders = _list_or_empty(row.get("source_traders"))
        implied_value = float(total_value * raw_target)
        source_traders_text = ",".join(str(item) for item in source_traders if str(item).strip())
        source_traders_human = "、".join(_label_trader(item) for item in source_traders if str(item).strip())
        override_reason = str(row.get("override_reason") or "")

        raw_rows.append(
            {
                "symbol": symbol,
                "owner_trader": owner_trader,
                "owner_trader_human": _label_trader(owner_trader),
                "source_traders": source_traders_text,
                "source_traders_human": source_traders_human,
                "raw_target_position": float(raw_target),
                "formal_target_position": float(_to_float(row.get("target_position")) or 0.0),
                "implied_value": implied_value,
                "override_reason": override_reason,
                "override_reason_human": _humanize_override_reason(override_reason),
            }
        )
        raw_target_gross += float(raw_target)
        raw_symbol_count += 1
        trader_target_map[owner_trader] = float(trader_target_map.get(owner_trader, 0.0) + float(raw_target))
        trader_symbol_count_map[owner_trader] = int(trader_symbol_count_map.get(owner_trader, 0) + 1)

    raw_target_gross = float(min(max(raw_target_gross, 0.0), 1.0))
    raw_position_value = float(total_value * raw_target_gross)
    raw_cash = float(max(total_value - raw_position_value, 0.0))

    formal_total_value = _to_float(portfolio.get("total_value"))
    formal_available_cash = _to_float(portfolio.get("available_cash"))
    formal_position_value = _to_float(portfolio.get("position_value"))
    formal_ratio = _to_float(portfolio.get("current_position_ratio"))
    if formal_position_value is None and formal_total_value is not None and formal_available_cash is not None:
        formal_position_value = float(max(formal_total_value - formal_available_cash, 0.0))
    if formal_ratio is None and formal_total_value and formal_total_value > 0.0 and formal_position_value is not None:
        formal_ratio = float(formal_position_value / formal_total_value)

    formal_orders = _dict_rows_or_empty(trading_plan.get("orders"))
    from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
        resolve_plan_total_order_value,
    )

    formal_total_order_value = resolve_plan_total_order_value(trading_plan) or 0.0
    raw_total_order_value = float(sum(_to_float(item.get("implied_value")) or 0.0 for item in raw_rows))

    per_trader_rows = [
        {
            "trader": trader,
            "raw_target_gross": float(trader_target_map.get(trader, 0.0)),
            "raw_symbol_count": int(trader_symbol_count_map.get(trader, 0)),
        }
        for trader in sorted(trader_target_map.keys())
    ]

    return {
        "available": bool(raw_rows),
        "raw_layer": {
            "title": "席位原始层",
            "account_mode": "shared_virtual_account_same_total_asset",
            "total_value": float(total_value),
            "available_cash": raw_cash,
            "position_value": raw_position_value,
            "position_ratio": raw_target_gross,
            "signal_count": raw_symbol_count,
            "order_count": raw_symbol_count,
            "total_order_value": raw_total_order_value,
            "rows": raw_rows,
            "per_trader_rows": per_trader_rows,
            "scope_note": "4个trader共享同一总资产视角；只保留学习/原始意图仓位，不叠加后续控仓、席位、执行约束。",
        },
        "formal_layer": {
            "title": "正式系统层",
            "total_value": formal_total_value,
            "available_cash": formal_available_cash,
            "position_value": formal_position_value,
            "position_ratio": formal_ratio,
            "signal_count": len(signals),
            "order_count": len(formal_orders),
            "total_order_value": formal_total_order_value,
            "scope_note": "当前正式交易计划，计划目标已经过交易政策、仓位预算、席位与可执行约束处理。",
        },
    }
