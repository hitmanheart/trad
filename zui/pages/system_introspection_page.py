"""系统内省Web界面

提供系统能力查询的可视化界面
"""

import streamlit as st

from zcore.introspection import SystemIntrospector


def render_system_introspection_page():
    """渲染系统内省页面"""
    st.title("🔍 系统内省 - System Introspection")
    st.markdown("---")

    # 初始化内省服务
    introspector = SystemIntrospector()

    # 创建标签页
    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        ["AI角色清单", "数据消费关系", "进化能力", "数据覆盖", "系统健康"]
    )

    # Tab 1: AI角色清单
    with tab1:
        st.header("🤖 AI角色清单")
        roles_data = introspector.get_registered_ai_roles()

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

    # Tab 2: 数据消费关系
    with tab2:
        st.header("📊 数据消费关系")
        consumption_data = introspector.get_data_consumption_map()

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

    # Tab 3: 进化能力
    with tab3:
        st.header("🧬 进化能力")
        evolution_data = introspector.get_evolution_capabilities()

        st.metric("进化状态", evolution_data["evolution_status"])

        st.subheader("可用框架")
        for framework in evolution_data["frameworks"]:
            with st.expander(f"**{framework['name']}** - {framework['type']}"):
                st.write(f"**状态**: {framework['status']}")
                st.write(f"**能力**: {', '.join(framework['capabilities'])}")

    # Tab 4: 数据覆盖
    with tab4:
        st.header("📁 数据覆盖状态")
        coverage_data = introspector.get_data_coverage_status()

        if coverage_data["status"] == "success":
            st.success("✅ 数据服务运行正常")
            if coverage_data.get("coverage"):
                st.json(coverage_data["coverage"])
        else:
            st.error(f"❌ 数据服务异常: {coverage_data.get('error', 'Unknown')}")

    # Tab 5: 系统健康
    with tab5:
        st.header("💚 系统健康报告")
        health_data = introspector.get_system_health_report()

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

    # 页脚
    st.markdown("---")
    st.caption(f"最后更新: {roles_data.get('timestamp', 'N/A')}")


if __name__ == "__main__":
    render_system_introspection_page()
