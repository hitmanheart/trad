"""
文件路径：zui/components/catalog_data_status_display.py
文件名：catalog_data_status_display.py
主要功能：数据目录状态组件（只展示可追溯的真实信息；不提供演示/模拟/硬编码业务数据）。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

import streamlit as st

from share.types.ui_types import ComponentMetadata, RenderContext
from zui.base.ui_base import BaseUIComponent

JsonDict = dict[str, object]


@runtime_checkable
class _CatalogDataProvider(Protocol):
    def get_catalog_data(self, *, force_refresh: bool) -> object: ...


@runtime_checkable
class _CatalogUiModelProvider(Protocol):
    def get_ui_data_model(
        self,
        *,
        include_detailed_coverage: bool,
        force_refresh: bool,
        cache_key_suffix: object,
    ) -> object: ...


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _format_bytes(num_bytes: int | float | None) -> str:
    if num_bytes is None:
        return "N/A"
    try:
        num = float(num_bytes)
    except (TypeError, ValueError, OverflowError):
        return "N/A"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if num < 1024.0:
            return f"{num:.2f}{unit}"
        num /= 1024.0
    return f"{num:.2f}PB"


class CatalogDataStatusDisplay(BaseUIComponent):
    """Catalog 数据状态显示组件（真实数据版）。"""

    def __init__(self, metadata: ComponentMetadata | None = None) -> None:
        if metadata is None:
            metadata = ComponentMetadata(
                name="catalog_data_status_display",
                display_name="数据目录状态",
                description="展示数据目录快照摘要等真实信息（不展示演示/模拟数据）",
                version="1.0.0",
                dependencies=["catalog_ui_service"],
            )

        super().__init__(metadata=metadata)

    def render(self, context: RenderContext | None = None) -> JsonDict:
        if context is not None:
            return self._render_with_context(context)
        return self._render_legacy()

    def _render_with_context(self, context: RenderContext) -> JsonDict:
        try:
            page_name = getattr(context, "page_name", None) or "unknown"
            self.logger.info("渲染数据目录状态组件: %s", page_name)
            return self._render_catalog_status()
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("上下文渲染失败: %s", e)
            st.error(f"数据目录状态渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_legacy(self) -> JsonDict:
        """传统渲染方法（向后兼容）。"""
        try:
            return self._render_catalog_status()
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("传统渲染失败: %s", e)
            st.error(f"数据目录状态渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_catalog_status(self) -> JsonDict:
        """渲染数据目录状态（仅真实信息，不做演示/模拟数据兜底）。"""
        st.subheader("📁 数据目录状态")

        force_refresh = st.button("🔄 刷新", key=f"{self.component_name}_refresh")

        catalog_ui_service: object | None = None
        try:
            catalog_ui_service = self.get_service("catalog_ui_service")
        except KeyError:
            catalog_ui_service = None

        if catalog_ui_service is None:
            st.warning(
                "catalog_ui_service 未注入：无法展示数据目录快照（不提供演示/模拟数据兜底）。"
            )
            return {"status": "error", "error": "catalog_ui_service not injected"}

        model: JsonDict = {}
        try:
            if isinstance(catalog_ui_service, _CatalogDataProvider):
                result = catalog_ui_service.get_catalog_data(force_refresh=force_refresh)
            elif isinstance(catalog_ui_service, _CatalogUiModelProvider):
                result = catalog_ui_service.get_ui_data_model(
                    include_detailed_coverage=True,
                    force_refresh=force_refresh,
                    cache_key_suffix=None,
                )
            else:
                result = {}
            model = _dict_or_empty(result)
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取 Catalog 状态失败: %s", e)
            st.error(f"获取 Catalog 状态失败: {e}")
            return {"status": "error", "error": str(e)}

        self._render_model_summary(model)
        return {"status": "success", "model": model}

    def _render_model_summary(self, model: JsonDict) -> None:
        """渲染模型摘要（保持真实口径；空/缺字段做降噪处理）。"""
        catalog_raw = model.get("catalog")
        catalog = _dict_or_empty(catalog_raw)

        status = str(catalog.get("status") or "unknown")
        data_dir = str(catalog.get("data_dir") or "")

        summary_raw = catalog.get("snapshot_summary")
        summary = _dict_or_empty(summary_raw)

        time_range_raw = model.get("time_range")
        time_range = _dict_or_empty(time_range_raw)

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("状态", status)
        with col2:
            st.metric("数据目录", data_dir or "N/A")
        with col3:
            entries_count = (
                summary.get("total_entries")
                if isinstance(summary.get("total_entries"), (int, float, str))
                else summary.get("entries_count")
                if isinstance(summary.get("entries_count"), (int, float, str))
                else summary.get("count")
                if isinstance(summary.get("count"), (int, float, str))
                else None
            )
            st.metric("条目数", str(entries_count) if entries_count is not None else "N/A")

        if summary:
            with st.expander("快照摘要", expanded=False):
                st.json(summary)

        if time_range:
            with st.expander("时间范围", expanded=False):
                st.json(time_range)

        with st.expander("原始模型", expanded=False):
            st.json(model)


__all__ = ["CatalogDataStatusDisplay"]
