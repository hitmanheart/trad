"""系统内省Web界面

提供系统能力查询的可视化界面
"""

import streamlit as st

from zcore.introspection import SystemIntrospector
from zui.base import ZBasePage


class SystemIntrospectionPage(ZBasePage):
    """系统内省页面类"""

    def __init__(self) -> None:
        """初始化系统内省页面"""
        super().__init__(page_name="system_introspection", title="🔍 系统内省")
        self.introspector = None

    # UnifiedBaseManager抽象方法实现
    def _initialize_impl(self) -> None:
        """初始化实现"""
        try:
            self.introspector = SystemIntrospector()
        except Exception as e:
            print(f"Failed to initialize SystemIntrospector: {e}")

    def _start_impl(self) -> None:
        """启动实现"""
        pass

    def _stop_impl(self) -> None:
        """停止实现"""
        pass

    def render_content(self) -> None:
        """渲染系统内省页面"""
        st.markdown("---")

        # 确保初始化
        if not self.introspector:
            try:
                self.introspector = SystemIntrospector()
            except Exception as e:
                st.error(f"❌ 无法初始化系统内省服务: {e}")
                return

        # 创建标签页
        tab1, tab2, tab3, tab4, tab5 = st.tabs(
            ["AI角色清单", "数据消费关系", "进化能力", "数据覆盖", "系统健康"]
        )

        # Tab 1: AI角色清单
        with tab1:
            self._render_ai_roles_tab()

        # Tab 2: 数据消费关系
        with tab2:
            self._render_data_consumption_tab()

        # Tab 3: 进化能力
        with tab3:
            self._render_evolution_capabilities_tab()

        # Tab 4: 数据覆盖
        with tab4:
            self._render_data_coverage_tab()

        # Tab 5: 系统健康
        with tab5:
            self._render_system_health_tab()

        # 页脚
        st.markdown("---")
        st.caption("系统内省仪表盘")

    def _render_ai_roles_tab(self) -> None:
        """渲染AI角色清单标签页"""
        st.header("🤖 AI角色清单")
        roles_data = self.introspector.get_registered_ai_roles()

        col1, col2 = st.columns(2)
        with col1:
            st.metric("AI角色数量", roles_data["total_count"])
        with col2:
            st.metric("系统组件", len(roles_data["system_components"]))

        st.subheader("AI交易角色")
        for role in roles_data["ai_roles"]:
            with st.expander(f"**{role['name']}** ({role['type']})"):
                st.write(f"**描述**: {role['description']}")
                st.write(f"**状态**: {role['status']}")
                st.write(f"**功能特性**: {', '.join(role['features'])}")

        st.subheader("系统组件")
        for comp in roles_data["system_components"]:
            st.write(f"- **{comp['name']}**: {comp['description']}")

    def _render_data_consumption_tab(self) -> None:
        """渲染数据消费关系标签页"""
        st.header("📊 数据消费关系")
        consumption_data = self.introspector.get_data_consumption_map()

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("数据类型", consumption_data["data_types"])
        with col2:
            st.metric("消费者", consumption_data["consumers"])
        with col3:
            st.metric("状态", consumption_data["coverage_status"])

        if consumption_data.get("relationships"):
            st.subheader("消费关系详情")
            st.json(consumption_data["relationships"])
        else:
            st.info("💡 数据治理系统需要初始化后才能显示详细关系")

    def _render_evolution_capabilities_tab(self) -> None:
        """渲染进化能力标签页"""
        st.header("🧬 进化能力")
        evolution_data = self.introspector.get_evolution_capabilities()

        st.metric("进化状态", evolution_data["evolution_status"])

        st.subheader("可用框架")
        for framework in evolution_data["frameworks"]:
            with st.expander(f"**{framework['name']}** - {framework['type']}"):
                st.write(f"**状态**: {framework['status']}")
                st.write(f"**能力**: {', '.join(framework['capabilities'])}")

    def _render_data_coverage_tab(self) -> None:
        """渲染数据覆盖标签页"""
        st.header("📁 数据覆盖状态")
        coverage_data = self.introspector.get_data_coverage_status()

        if coverage_data["status"] == "success":
            st.success("✅ 数据服务运行正常")
            if coverage_data.get("coverage"):
                st.json(coverage_data["coverage"])
        else:
            st.error(f"❌ 数据服务异常: {coverage_data.get('error', 'Unknown')}")

    def _render_system_health_tab(self) -> None:
        """渲染系统健康标签页"""
        st.header("💚 系统健康报告")
        health_data = self.introspector.get_system_health_report()

        # 总体状态
        status_color = "green" if health_data["overall_status"] == "healthy" else "orange"
        st.markdown(f"### 总体状态: :{status_color}[{health_data['overall_status'].upper()}]")

        # 组件健康
        st.subheader("组件健康状态")
        for comp in health_data["components"]:
            col1, col2, col3 = st.columns([2, 2, 4])
            with col1:
                icon = "✅" if comp["health"] == "ok" else "⚠️"
                st.write(f"{icon} {comp['name']}")
            with col2:
                st.write(comp["health"])
            with col3:
                status_text = comp.get("error", comp["status"])
                st.write(status_text)


def render_system_introspection_page():
    """渲染系统内省页面（向后兼容）"""
    page = SystemIntrospectionPage()
    page.render()


# 导出类和函数供其他模块使用
__all__ = ["SystemIntrospectionPage", "render_system_introspection_page"]


if __name__ == "__main__":
    render_system_introspection_page()
