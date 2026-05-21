"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_exporters.py
文件名：trading_plan_page_exporters.py
文件职责：
- TradingPlanPage 的导出功能（文本/CSV）与相关 UI 渲染；
- 从 zui/pages/trading_plan_page.py 拆分，保持行为不变，降低主文件体积。
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from share.types import TradingActionType


def export_trading_plan_as_text(full_plan: dict[str, Any]) -> str:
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
    market_env = full_plan.get("market_env", {})
    for key, value in market_env.items():
        lines.append(f"  {key}: {value}")
    lines.append("")

    # 资金状况
    lines.append("【资金状况】")
    portfolio = full_plan.get("portfolio", {})
    lines.append(f"  总资产: ¥{portfolio.get('total_value', 0):,.2f}")
    lines.append(f"  可用现金: ¥{portfolio.get('available_cash', 0):,.2f}")
    lines.append(f"  持仓市值: ¥{portfolio.get('position_value', 0):,.2f}")
    lines.append(f"  当前仓位: {portfolio.get('current_position_ratio', 0):.1%}")
    lines.append("")

    # 操作建议
    lines.append("【操作建议】")
    trading_plan = full_plan.get("trading_plan", {})
    orders = trading_plan.get("orders", [])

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


def export_trading_plan_as_csv(full_plan: dict[str, Any]) -> str:
    """导出为CSV格式（保持原 TradingPlanPage._export_as_csv 行为）。"""
    import io

    output = io.StringIO()

    # CSV标题
    headers = [
        "股票代码",
        "操作类型",
        "当前仓位",
        "订单目标仓位",
        "订单仓位变化",
        "交易金额",
        "止损",
        "止盈",
        "持仓周期",
        "操作理由",
    ]
    output.write(",".join(headers) + "\n")

    # 数据行
    trading_plan = full_plan.get("trading_plan", {})
    orders = trading_plan.get("orders", [])

    for order in orders:
        action_type = order.get("action_type")
        if isinstance(action_type, TradingActionType):
            action_str = action_type.get_description()
        else:
            action_str = order.get("action", "unknown")

        row = [
            order.get("symbol", ""),
            action_str,
            f"{order.get('current_position', 0):.2%}",
            f"{order.get('target_position', 0):.2%}",
            f"{order.get('position_change', 0):.2%}",
            f"{order.get('value', 0):.2f}",
            order.get("stop_loss", "待定"),
            order.get("target_profit", "待定"),
            order.get("holding_period", "待定"),
            str(order.get("reason", "")).replace(",", ";"),  # 避免逗号干扰CSV
        ]
        output.write(",".join(row) + "\n")

    return output.getvalue()


def render_export_options(*, full_plan: dict[str, Any]) -> None:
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
