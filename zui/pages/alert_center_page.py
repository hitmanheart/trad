"""告警中心页面模块"""

from typing import Any

import streamlit as st

from zinfra.web_performance.optimization_engine import get_unified_optimization_engine
from zui.base.base_page import BasePage

# 忽略导入错误的类型检查
# pyright: reportMissingImports=false


class AlertCenterPage(BasePage):
    """警报中心页面"""

    def __init__(self, metadata: dict[str, Any] | None = None):
        """初始化告警中心页面"""
        super().__init__(page_name="alert_center", title="告警中心")
        self.metadata = metadata or {}
        self.optimizer = get_unified_optimization_engine()

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "page_name": "alert_center",
            "page_title": "告警中心",
            "description": "系统告警监控和管理",
            "version": "1.0.0",
            "refresh_interval": 10,
        }

    def _initialize(self, **kwargs) -> None:
        """执行页面特定的初始化"""

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新回调"""

    def _perform_health_check(self) -> dict[str, Any]:
        """执行页面特定的健康检查"""
        return {"page_health": "ok", "alerts_status": "monitoring"}

    # UnifiedBaseManager抽象方法实现
    def _initialize_impl(self) -> None:
        """初始化实现"""
        pass

    def _start_impl(self) -> None:
        """启动实现"""
        pass

    def _stop_impl(self) -> None:
        """停止实现"""
        pass

    def _post_stop(self) -> None:
        """停止后处理"""
        pass

    def render_content(self) -> None:
        """渲染警报中心主界面"""
        try:
            from zui.pages.alert_center_page_modules import (
                render_config_management_tab,
                render_history_alerts_tab,
                render_realtime_alerts_tab,
            )

            st.title(self.title)
            st.caption("系统告警监控和管理（使用演示数据）")

            # 创建标签页
            tab1, tab2, tab3 = st.tabs(
                [
                    "🔔 实时告警",
                    "📋 历史告警",
                    "⚙️ 配置管理",
                ]
            )

            with tab1:
                render_realtime_alerts_tab(self)

            with tab2:
                render_history_alerts_tab(self)

            with tab3:
                render_config_management_tab(self)

        except Exception as e:
            st.error(f"页面渲染失败: {e!s}")

    def _render_metrics_grid(
        self, title: str | None, metrics_data: list[dict], num_columns: int = 4
    ) -> None:
        """数据驱动的指标网格渲染方法

        Args:
            title: 指标网格标题
            metrics_data: 指标数据列表，每个元素包含 label, value, delta, delta_color 等字段
            num_columns: 列数
        """
        if title:
            st.subheader(title)

        # 创建列布局
        columns = st.columns(num_columns)

        for i, metric in enumerate(metrics_data):
            col_index = i % num_columns
            with columns[col_index]:
                st.metric(
                    label=metric["label"],
                    value=metric["value"],
                    delta=metric.get("delta"),
                    delta_color=metric.get("delta_color", "normal"),
                )


# Page Factory兼容的render函数
def render_alert_center():
    """渲染告警中心页面（Page Factory入口）"""
    page = AlertCenterPage()
    page.render_content()
