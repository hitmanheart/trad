"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_order_renderers.py
文件名：trading_plan_page_order_renderers.py
文件职责：承接 TradingPlan 页面中订单分组渲染与订单卡片渲染，减少主页面文件体积。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import SupportsFloat, SupportsIndex

import streamlit as st

from share.types import TradingActionType

_ACTION_CONFIG = {
    "CLEAR": {"title": "🔴 清仓", "color": "red", "icon": "⛔"},
    "REDUCE": {"title": "🟠 减仓", "color": "orange", "icon": "⬇️"},
    "ADD": {"title": "🟢 增仓", "color": "green", "icon": "⬆️"},
    "NEW": {"title": "🟢 新建仓", "color": "green", "icon": "🆕"},
    "HOLD": {"title": "⚪ 持有", "color": "gray", "icon": "➖"},
}

JsonDict = dict[str, object]
StockNameMapLoader = Callable[[], dict[str, str]]
StockNameLookup = Callable[[object, dict[str, str] | None], str]


def _to_float(value: object, default: float = 0.0) -> float:
    try:
        if isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default


def render_orders_by_action(
    *,
    orders_by_action: dict[str, list[JsonDict]],
    load_stock_name_map_for_ui: StockNameMapLoader,
    lookup_stock_name_for_ui: StockNameLookup,
) -> None:
    name_map = load_stock_name_map_for_ui()
    for action_type, config in _ACTION_CONFIG.items():
        orders = orders_by_action.get(action_type, [])
        if not orders:
            continue
        st.markdown(f"#### {config['title']} ({len(orders)}只)")
        for order in orders:
            render_order_card(
                order=order,
                config=config,
                name_map=name_map,
                lookup_stock_name_for_ui=lookup_stock_name_for_ui,
            )
        st.markdown("")


def render_order_card(
    *,
    order: JsonDict,
    config: dict[str, str],
    lookup_stock_name_for_ui: StockNameLookup,
    name_map: dict[str, str] | None = None,
) -> None:
    symbol = order.get("symbol", "未知")
    stock_name = lookup_stock_name_for_ui(symbol, name_map)
    symbol_display = f"{symbol} {stock_name}" if stock_name else str(symbol)
    description = order.get("description", "无描述")

    if not description or description == "无描述":
        action_type = order.get("action_type")
        if isinstance(action_type, TradingActionType):
            description = f"{symbol_display}: {action_type.get_description()}"
        else:
            description = f"{symbol_display}: {order.get('action', 'unknown')}"
    elif stock_name and str(symbol) in str(description) and stock_name not in str(description):
        description = str(description).replace(str(symbol), symbol_display, 1)

    with st.container():
        col1, col2 = st.columns([3, 1])
        with col1:
            st.markdown(f"**{config['icon']} {description}**")
        with col2:
            value = order.get("value", 0)
            st.markdown(f"`¥{_to_float(value):,.0f}`")
            ex = order.get("executable")
            if isinstance(ex, dict) and ex.get("status") == "success":
                try:
                    qty = int(ex.get("quantity") or 0)
                except (TypeError, ValueError, OverflowError):
                    qty = 0
                if qty > 0:
                    st.caption(f"{qty}股")

    with st.expander("查看详情", expanded=False):
        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**基本信息**")
            st.text(f"股票代码: {symbol}")
            if stock_name:
                st.text(f"股票名称: {stock_name}")
            st.text(f"订单股数: {int(_to_float(order.get('quantity') or order.get('shares')))}")
            st.text(f"订单金额: ¥{_to_float(order.get('value')):,.2f}")
            if order.get("price") not in {None, ""}:
                st.text(f"参考价格: ¥{_to_float(order.get('price')):,.2f}")

        with col2:
            st.markdown("**风控信息**")
            st.text(f"止损: {order.get('stop_loss', '待定')}")
            st.text(f"止盈: {order.get('target_profit', '待定')}")
            st.text(f"持仓周期: {order.get('holding_period', '待定')}")

        if "reason" in order and order["reason"]:
            st.markdown("**操作理由**")
            st.info(order["reason"])

        st.markdown("**技术指标**")
        col1, col2, col3 = st.columns(3)
        with col1:
            st.text(f"信号强度: {_to_float(order.get('signal_strength')):.2f}")
        with col2:
            st.text(f"优先级: {_to_float(order.get('priority')):.2f}")
        with col3:
            st.text(f"交易成本: ¥{_to_float(order.get('transaction_cost')):.2f}")

    st.markdown("---")
