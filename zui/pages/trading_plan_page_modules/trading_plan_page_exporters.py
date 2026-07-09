"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_exporters.py
文件名：trading_plan_page_exporters.py
文件职责：
- TradingPlanPage 的导出功能（文本/CSV）与相关 UI 渲染；
- 从 zui/pages/trading_plan_page.py 拆分，保持行为不变，降低主文件体积。
"""

from __future__ import annotations

import io

import streamlit as st

from share.types import TradingActionType

JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _dict_rows_or_empty(value: object) -> list[JsonDict]:
    return [_dict_or_empty(item) for item in value] if isinstance(value, list) else []


def _float_or_zero(value: object) -> float:
    try:
        if isinstance(value, str | bytes | bytearray | int | float):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return 0.0


def export_trading_plan_as_text(full_plan: JsonDict) -> str:
    """导出为文本格式（保持原 TradingPlanPage._export_as_text 行为）。"""
    lines: list[str] = []
    lines.append("=" * 60)
    lines.append("交易计划")
    lines.append("=" * 60)
    lines.append(f"计划日期: {full_plan['date']}")
    lines.append(f"生成时间: {full_plan['generated_at']}")
    lines.append("")

    # 市场环境
    lines.append("【市场环境】")
    market_env = _dict_or_empty(full_plan.get("market_env"))
    for key, value in market_env.items():
        lines.append(f"  {key}: {value}")
    lines.append("")

    # 资金状况
    lines.append("【资金状况】")
    portfolio = _dict_or_empty(full_plan.get("portfolio"))
    lines.append(f"  总资产: ¥{_float_or_zero(portfolio.get('total_value')):,.2f}")
    lines.append(f"  可用现金: ¥{_float_or_zero(portfolio.get('available_cash')):,.2f}")
    lines.append(f"  持仓市值: ¥{_float_or_zero(portfolio.get('position_value')):,.2f}")
    lines.append(f"  当前仓位: {_float_or_zero(portfolio.get('current_position_ratio')):.1%}")
    lines.append("")

    # 操作建议
    lines.append("【操作建议】")
    trading_plan = _dict_or_empty(full_plan.get("trading_plan"))
    orders = _dict_rows_or_empty(trading_plan.get("orders"))

    if orders:
        for i, order in enumerate(orders, 1):
            lines.append(f"\n{i}. {order.get('description', '无描述')}")
            lines.append(f"   止损: {order.get('stop_loss', '待定')}")
            lines.append(f"   止盈: {order.get('target_profit', '待定')}")
            lines.append(f"   持仓周期: {order.get('holding_period', '待定')}")
            if "reason" in order and order["reason"]:
                lines.append(f"   理由: {order['reason']}")
    else:
        lines.append("  无操作建议")

    lines.append("")
    lines.append("=" * 60)
    lines.append("本计划仅供参考,不构成投资建议")
    lines.append("=" * 60)

    return "\n".join(lines)


def export_trading_plan_as_csv(full_plan: JsonDict) -> str:
    """导出为CSV格式（保持原 TradingPlanPage._export_as_csv 行为）。"""
    output = io.StringIO()

    # CSV标题
    headers = [
        "股票代码",
        "操作类型",
        "订单股数",
        "交易金额",
        "止损",
        "止盈",
        "持仓周期",
        "操作理由",
    ]
    output.write(",".join(headers) + "\n")

    # 数据行
    trading_plan = _dict_or_empty(full_plan.get("trading_plan"))
    orders = _dict_rows_or_empty(trading_plan.get("orders"))

    for order in orders:
        action_type = order.get("action_type")
        if isinstance(action_type, TradingActionType):
            action_str = action_type.get_description()
        else:
            action_str = str(order.get("action") or "unknown")

        row = [
            str(order.get("symbol") or ""),
            action_str,
            str(order.get("quantity") or order.get("shares") or ""),
            f"{_float_or_zero(order.get('value')):.2f}",
            str(order.get("stop_loss") or "待定"),
            str(order.get("target_profit") or "待定"),
            str(order.get("holding_period") or "待定"),
            str(order.get("reason", "")).replace(",", ";"),  # 避免逗号干扰CSV
        ]
        output.write(",".join(row) + "\n")

    return output.getvalue()


def render_export_options(*, full_plan: JsonDict) -> None:
    """渲染导出选项（保持原 TradingPlanPage._render_export_options 行为）。"""
    st.subheader("📤 导出计划")

    col1, col2 = st.columns(2)

    with col1:
        if st.button("📄 导出为文本", use_container_width=True):
            text_content = export_trading_plan_as_text(full_plan)
            st.download_button(
                label="⬇️ 下载文本文件",
                data=text_content,
                file_name=f"trading_plan_{full_plan['date']}.txt",
                mime="text/plain",
                use_container_width=True,
            )

    with col2:
        if st.button("📊 导出为CSV", use_container_width=True):
            csv_content = export_trading_plan_as_csv(full_plan)
            st.download_button(
                label="⬇️ 下载CSV文件",
                data=csv_content,
                file_name=f"trading_plan_{full_plan['date']}.csv",
                mime="text/csv",
                use_container_width=True,
            )
