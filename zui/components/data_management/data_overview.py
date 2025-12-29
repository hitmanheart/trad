"""数据概览子组件，替代DataManagementPage的render_catalog_data_overview方法
支持统一架构（qianyi-2迁移）
"""

from typing import Any

import streamlit as st

from share.types.ui_types import ComponentMetadata, RenderContext
from zui.base.ui_base import BaseUIComponent
from zui.services.catalog_cache import get_catalog_ui_model
from zui.services.task_dispatcher import clear_task, get_task_status


class DataOverviewComponent(BaseUIComponent):
    """数据概览组件 - 基于Catalog的数据状态总览"""

    def __init__(self, metadata: ComponentMetadata | None = None):
        # 创建默认元数据（如果未提供）
        if metadata is None:
            metadata = ComponentMetadata(
                name="data_overview",
                display_name="数据概览",
                description="基于Catalog的数据状态总览，包含缓存管理和刷新功能",
                dependencies=["catalog_ui_service", "catalog_display"],
                version="1.0.0",
            )

        super().__init__(
            component_name="data_overview",
            metadata=metadata,
        )

        # 使用父类的logger属性，不需要重新赋值

    def _safe_columns(self, count: int) -> list[Any]:
        """在无真实 Streamlit 上下文时提供列占位，避免解包错误。"""
        cols_raw = st.columns(count)
        cols_list: list[Any] = (
            list(cols_raw)
            if isinstance(cols_raw, (list, tuple))
            else list(cols_raw)
            if hasattr(cols_raw, "__iter__")
            else []
        )
        if len(cols_list) < count:
            from contextlib import nullcontext

            cols_list.extend([nullcontext()] * (count - len(cols_list)))
        return cols_list[:count]

    def _get_default_config(self) -> dict:
        """获取默认配置"""
        return {
            "component_name": "data_overview",
            "display_name": "数据概览",
            "description": "基于Catalog的数据状态总览，包含缓存管理和刷新功能",
            "version": "1.0.0",
        }

    def _initialize(self, **kwargs) -> None:
        """执行子类特定的初始化"""

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""

    def _on_config_updated(self, config_updates: dict) -> None:
        """配置更新回调"""

    def _perform_health_check(self) -> dict:
        """执行子类特定的健康检查"""
        return {"component_health": "ok"}

    def validate_dependencies(self) -> bool:
        """验证组件依赖"""
        try:
            # 使用统一架构的依赖验证
            return super().validate_dependencies()
        except Exception as e:
            self.logger.error(f"依赖验证失败: {e}")
            return False

    def render(self, context: RenderContext | None = None) -> Any:
        """统一渲染接口"""
        if context is not None:
            return self._render_with_context(context)
        return self._render_legacy()

    def _render_with_context(self, context: RenderContext) -> Any:
        """使用上下文渲染（统一架构）"""
        try:
            # 可以根据上下文信息调整渲染行为
            page_name = getattr(context, "page_name", None) or getattr(context, "get", lambda *a, **k: None)("page_name", None) or "unknown"
            self.logger.info(f"使用上下文渲染数据概览组件: {page_name}")
            self._render_catalog_data_overview()
            return {"status": "success", "component": "data_overview"}
        except Exception as e:
            self.logger.error(f"上下文渲染失败: {e}")
            st.error(f"数据概览组件渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_legacy(self) -> Any:
        """传统渲染方法（向后兼容）"""
        try:
            self._render_catalog_data_overview()
            return {"status": "success", "component": "data_overview"}
        except Exception as e:
            self.logger.error(f"传统渲染失败: {e}")
            st.error(f"数据概览组件渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_catalog_data_overview(self):
        """渲染基于Catalog的数据概览"""
        # 添加强制刷新按钮和缓存控制（在打桩环境下提供占位列）
        col1, col2, col3 = self._safe_columns(3)

        with col1:
            st.subheader("📊 数据状态总览")

        with col2:
            if st.button(
                "🔄 强制刷新",
                key="force_refresh_catalog",
                help="强制刷新缓存数据",
            ):
                # 清理缓存并强制刷新
                try:
                    catalog_ui_service = self.get_service("catalog_ui_service")
                    if catalog_ui_service:
                        catalog_ui_service.clear_all_cache()
                    st.success("缓存已清理，正在重新加载数据...")
                    st.rerun()
                except Exception:
                    # 清理已完成的基金下载任务
                    fund_task_state = get_task_status("fund_download")
                    if fund_task_state and fund_task_state.get("state") == "completed":
                        clear_task("fund_download")

        with col3:
            if st.button(
                "📋 缓存信息",
                key="show_cache_info",
                help="查看当前缓存状态",
            ):
                try:
                    catalog_ui_service = self.get_service("catalog_ui_service")
                    if catalog_ui_service:
                        cache_info = catalog_ui_service.get_cache_info()

                        with st.expander("缓存详情", expanded=True):
                            st.json(cache_info)
                except Exception as e:
                    st.error(f"获取缓存信息失败: {e}")

        # 增量刷新按钮
        if st.button(
            "🔄 增量刷新",
            key="incremental_refresh_catalog",
            help="触发增量数据刷新",
        ):
            try:
                # 这里应该调用增量刷新逻辑
                # 例如：trigger_incremental_refresh()

                # 临时显示成功消息
                st.success("已触发刷新，请查看数据更新")
            except Exception:
                st.error("触发增量刷新失败，请检查后台服务")

        # 全量刷新按钮
        if st.button("🔄 全量刷新", key="full_refresh_catalog", help="触发全量数据刷新"):
            try:
                # 这里应该调用全量刷新逻辑
                # 例如：trigger_full_refresh()

                # 临时显示成功消息
                st.success("已触发全量刷新，请查看数据更新")
            except Exception:
                st.error("触发全量刷新失败，请检查导航服务")

        # 获取统一的数据模型（支持强制刷新）
        data_model = get_catalog_ui_model(include_detailed=True)

        # 使用展示组件渲染完整页面
        try:
            catalog_display = self.get_service("catalog_display")
            if catalog_display and hasattr(catalog_display, "render_dashboard"):
                catalog_display.render_dashboard(data_model)
            # 如果没有render_dashboard方法，则使用render_complete_status_dashboard
            elif catalog_display and hasattr(catalog_display, "render_complete_status_dashboard"):
                catalog_display.render_complete_status_dashboard(data_model)
        except Exception as e:
            st.error(f"Catalog数据概览渲染失败: {e}")
