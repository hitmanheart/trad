"""配置管理标签页渲染器

此模块负责渲染配置管理标签页的UI界面。
采用纯函数设计，接收 page_instance 参数以访问页面状态。
"""

import logging
from datetime import datetime

import pandas as pd
import streamlit as st

from zui.pages.alert_center_page_modules.alert_business_logic import (
    load_alert_config_mock,
)

_module_logger = logging.getLogger(__name__)


def render_config_management_tab(page_instance) -> None:
    """渲染配置管理标签页

    Args:
        page_instance: AlertCenterPage 实例（访问其属性）
    """
    try:
        st.subheader("⚙️ 告警配置管理")

        # 加载当前配置
        config = load_alert_config_mock()

        # 显示全局设置
        with st.expander("🌐 全局设置", expanded=True):
            col1, col2 = st.columns(2)

            with col1:
                max_alerts = st.number_input(
                    "每小时最大告警数",
                    min_value=1,
                    max_value=1000,
                    value=config["global_settings"]["max_alerts_per_hour"],
                    help="限制每小时可触发的最大告警数量",
                )
                retention_days = st.number_input(
                    "告警保留天数",
                    min_value=1,
                    max_value=365,
                    value=config["global_settings"]["alert_retention_days"],
                    help="告警记录保留的天数",
                )

            with col2:
                enable_sound = st.checkbox(
                    "启用声音提示",
                    value=config["global_settings"]["enable_sound"],
                    help="新告警时播放声音",
                )
                enable_popup = st.checkbox(
                    "启用弹窗提示",
                    value=config["global_settings"]["enable_popup"],
                    help="新告警时显示弹窗",
                )

        st.markdown("---")

        # 显示告警规则
        st.subheader("📋 告警规则")

        # 规则统计
        rules = config["rules"]
        enabled_count = sum(1 for r in rules if r["enabled"])
        disabled_count = len(rules) - enabled_count

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("总规则数", len(rules))
        with col2:
            st.metric("已启用", enabled_count)
        with col3:
            st.metric("已禁用", disabled_count)

        st.markdown("---")

        # 规则列表
        st.subheader("规则详情")

        # 转换为DataFrame显示
        rules_data = []
        for rule in rules:
            rules_data.append(
                {
                    "ID": rule["id"],
                    "规则名称": rule["name"],
                    "类型": rule["type"],
                    "状态": "✅ 启用" if rule["enabled"] else "❌ 禁用",
                    "阈值": rule["threshold"],
                    "时间范围": rule["timeframe"],
                    "严重程度": rule["severity"],
                    "通知方式": ", ".join(rule["notification"]),
                }
            )

        df_rules = pd.DataFrame(rules_data)
        st.dataframe(df_rules, use_container_width=True, hide_index=True)

        # 规则操作
        st.markdown("---")
        st.subheader("规则操作")

        col1, col2, col3 = st.columns(3)
        with col1:
            if st.button("➕ 添加新规则", use_container_width=True):
                st.info("添加新规则功能开发中...")
        with col2:
            if st.button("🔄 重新加载规则", use_container_width=True):
                st.success("规则已重新加载")
        with col3:
            if st.button("💾 保存配置", type="primary", use_container_width=True):
                # 保存配置到session_state
                new_config = {
                    "global_settings": {
                        "max_alerts_per_hour": max_alerts,
                        "alert_retention_days": retention_days,
                        "enable_sound": enable_sound,
                        "enable_popup": enable_popup,
                    },
                    "rules": rules,
                    "updated_at": datetime.now().isoformat(),
                }
                st.session_state["alert_config"] = new_config
                st.success("✅ 配置已保存到Session State")
                st.info("💡 配置已临时保存，重启后会重置")

    except Exception as e:
        _module_logger.error(f"渲染配置管理标签页失败: {e}", exc_info=True)
        st.error(f"渲染配置管理失败: {e!s}")
