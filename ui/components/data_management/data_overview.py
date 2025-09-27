"""
数据概览子组件
迁移自DataManagementPage的_render_catalog_data_overview方法
"""


import streamlit as st

from contracts.ui_components import ComponentMetadata, RenderContext, SubPageComponent
from ui.services.catalog_cache import clear_catalog_ui_model_cache, get_catalog_ui_model
from ui.services.task_dispatcher import clear_task, get_task_status


class DataOverviewComponent(SubPageComponent):
    """数据概览组件 - 基于Catalog的数据状态总览"""
    
    def __init__(self, context: RenderContext = None):
        metadata = ComponentMetadata(
            name="data_overview",
            display_name="数据概览",
            description="基于Catalog的数据状态总览，包含缓存管理和刷新功能",
            version="1.0.0",
            dependencies=["catalog_ui_service", "catalog_display"]
        )
        super().__init__(metadata)
        
        # 从上下文注入服务
        if context and context.session_data:
            for service_name in ["catalog_ui_service", "catalog_display"]:
                if service_name in context.session_data:
                    self.inject_service(service_name, context.session_data[service_name])
    
    def validate_dependencies(self) -> bool:
        """验证组件依赖是否满足"""
        try:
            # 检查必需的服务是否可用
            required_services = ["catalog_ui_service", "catalog_display"]
            for service_name in required_services:
                if service_name not in self._services:
                    return False
            return True
        except Exception:
            return False
    
    def render(self, context: RenderContext) -> None:
        """渲染数据概览组件"""
        try:
            self._render_catalog_data_overview()
        except Exception as e:
            st.error(f"数据概览组件渲染失败: {e}")
    
    def _render_catalog_data_overview(self):
        """渲染基于Catalog的数据概览"""
        try:
            # 添加强制刷新按钮和缓存控制
            col1, col2, col3, col4, col5 = st.columns([2, 1, 1, 1, 1])

            with col1:
                st.subheader("📊 数据状态总览")

            with col2:
                if st.button(
                    "🔄 强制刷新", key="force_refresh_catalog", help="强制刷新所有缓存数据"
                ):
                    # 清理缓存并强制刷新
                    catalog_ui_service = self.get_service("catalog_ui_service")
                    if catalog_ui_service:
                        catalog_ui_service.clear_cache()
                    clear_catalog_ui_model_cache()
                    st.success("缓存已清理，正在重新加载数据...")
                    st.experimental_rerun()

            # 清理已完成的基金下载任务
            fund_task_state = get_task_status("fund_download")
            if fund_task_state and fund_task_state.get("state") in {"completed", "error"}:
                clear_task("fund_download")

            with col3:
                if st.button("📋 缓存信息", key="cache_info_catalog", help="查看当前缓存状态"):
                    cache_info = {}
                    catalog_ui_service = self.get_service("catalog_ui_service")
                    if catalog_ui_service:
                        cache_info = catalog_ui_service.get_cache_info()
                    cache_info.setdefault("streamlit_cache_ttl", "120s")

                    with st.expander("缓存详情", expanded=True):
                        st.json(cache_info)

            with col4:
                if st.button(
                    "🔄 增量刷新", key="incremental_refresh_catalog", help="触发增量数据刷新"
                ):
                    catalog_ui_service = self.get_service("catalog_ui_service")
                    success = (
                        catalog_ui_service.trigger_catalog_refresh("incremental")
                        if catalog_ui_service
                        else False
                    )

                    if success:
                        clear_catalog_ui_model_cache()
                        st.success("已触发增量刷新，请稍后查看数据更新")
                    else:
                        st.error("触发增量刷新失败，请检查后台服务")

            with col5:
                if st.button("🔄 全量刷新", key="full_refresh_catalog", help="触发全量数据刷新"):
                    catalog_ui_service = self.get_service("catalog_ui_service")
                    success = (
                        catalog_ui_service.trigger_catalog_refresh("full")
                        if catalog_ui_service
                        else False
                    )

                    if success:
                        clear_catalog_ui_model_cache()
                        st.success("已触发全量刷新，请稍后查看数据更新")
                    else:
                        st.error("触发全量刷新失败，请检查后台服务")

            # 获取统一的数据模型（支持强制刷新）
            data_model = get_catalog_ui_model(include_detailed=True)

            # 使用展示组件渲染完整仪表板
            catalog_display = self.get_service("catalog_display")
            if hasattr(catalog_display, "render_dashboard"):
                catalog_display.render_dashboard(data_model)
            else:
                # 如果没有render_dashboard方法，使用render_complete_status_dashboard
                catalog_display.render_complete_status_dashboard(data_model)

        except Exception as e:
            st.error(f"Catalog数据概览渲染失败: {e}")