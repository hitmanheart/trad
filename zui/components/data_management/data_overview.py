"""数据概览子组件，替代DataManagementPage的render_catalog_data_overview方法
支持统一架构（qianyi-2迁移）
"""

from contextlib import nullcontext
from pathlib import Path
from typing import TYPE_CHECKING

import streamlit as st

from share.types.ui_types import ComponentMetadata, RenderContext
from zui.base.ui_base import BaseUIComponent
from zui.services.catalog_cache import get_catalog_ui_model

if TYPE_CHECKING:
    from zui.components.readiness_gate import ReadinessCheck, render_readiness_gate
else:
    try:
        from zui.components.readiness_gate import (
            ReadinessCheck as _RuntimeReadinessCheck,
            render_readiness_gate as _runtime_render_readiness_gate,
        )
    except ImportError:
        ReadinessCheck = None
        render_readiness_gate = None
    else:
        ReadinessCheck = _RuntimeReadinessCheck
        render_readiness_gate = _runtime_render_readiness_gate


class DataOverviewComponent(BaseUIComponent):
    """数据概览组件 - 基于Catalog的数据状态总览"""

    def __init__(self, metadata: ComponentMetadata | None = None) -> None:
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

    def _safe_columns(self, count: int) -> list[object]:
        """在无真实 Streamlit 上下文时提供列占位，避免解包错误。"""
        cols_raw = st.columns(count)
        cols_list: list[object] = (
            list(cols_raw)
            if isinstance(cols_raw, (list, tuple))
            else list(cols_raw)
            if hasattr(cols_raw, "__iter__")
            else []
        )
        if len(cols_list) < count:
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
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("依赖验证失败: %s", e)
            return False

    def render(self, context: RenderContext | None = None) -> dict[str, str]:
        """统一渲染接口"""
        if context is not None:
            return self._render_with_context(context)
        return self._render_legacy()

    def _render_with_context(self, context: RenderContext) -> dict[str, str]:
        """使用上下文渲染（统一架构）"""
        try:
            # 可以根据上下文信息调整渲染行为
            page_name = getattr(context, "page_name", None) or getattr(context, "get", lambda *a, **k: None)("page_name", None) or "unknown"
            self.logger.info("使用上下文渲染数据概览组件: %s", page_name)
            self._render_catalog_data_overview()
            return {"status": "success", "component": "data_overview"}
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("上下文渲染失败: %s", e)
            st.error(f"数据概览组件渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_legacy(self) -> dict[str, str]:
        """传统渲染方法（向后兼容）"""
        try:
            self._render_catalog_data_overview()
            return {"status": "success", "component": "data_overview"}
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("传统渲染失败: %s", e)
            st.error(f"数据概览组件渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_catalog_data_overview(self):
        """渲染基于 Catalog 的数据概览（只读/真实数据版）"""
        col1, col2, col3 = self._safe_columns(3)

        # Readiness Gate Lite：避免依赖不就绪时展示误导信息
        try:
            if ReadinessCheck is not None and render_readiness_gate is not None:
                data_dir_ok = Path("/app/trad_data").exists()
                _ = render_readiness_gate(
                    [ReadinessCheck(name="数据目录可访问", ok=data_dir_ok, hint="/app/trad_data")],
                    title="就绪检查",
                    expanded=False,
                    block_on_fail=False,
                )
        except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
            pass

        with col1:
            st.subheader("📊 数据状态总览")

        with col2:
            if st.button(
                "🔄 刷新目录快照",
                key="refresh_catalog_snapshot",
                help="会扫描数据目录生成快照（不生成演示数据）",
                use_container_width=True,
            ):
                try:
                    _ = get_catalog_ui_model(include_detailed=True, force_refresh=True)
                    st.success("目录快照已刷新")
                    st.rerun()
                except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                    st.error(f"刷新目录快照失败: {e}")

        with col3:
            st.caption("缓存详情、增量刷新、全量刷新已从正式 UI 移除；正式入口请走 scheduler/工具脚本。")

        # 渲染目录快照摘要（真实数据优先；不可用则空态）
        try:
            catalog_display = self.get_service("catalog_display")
            if catalog_display and hasattr(catalog_display, "render"):
                catalog_display.render()
            else:
                st.info("catalog_display 未注入：无法展示目录快照（不提供演示/模拟数据兜底）。")
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            st.error(f"数据概览渲染失败: {e}")
