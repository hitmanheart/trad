"""Catalog数据状态显示组件

提供数据目录状态的可视化显示功能：
- 数据源状态监控
- 数据质量指标
- 更新状态跟踪
- 异常状态告警

已迁移到统一UI组件架构，支持依赖注入和上下文渲染
"""

from datetime import datetime, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from share.types.ui_types import ComponentMetadata, RenderContext
from zui.base.ui_base import BaseUIComponent


class CatalogDataStatusDisplay(BaseUIComponent):
    """Catalog数据状态显示组件

    显示数据目录的各种状态信息，包括数据源状态、
    质量指标、更新时间等
    """

    def __init__(self, metadata: ComponentMetadata | None = None):
        """初始化Catalog数据状态显示组件

        Args:
            metadata: 组件元数据

        """
        # 创建默认元数据
        if metadata is None:
            metadata = ComponentMetadata(
                name="catalog_data_status_display",
                display_name="数据目录状态显示",
                description="显示数据目录的各种状态信息，包括数据源状态、质量指标、更新时间等",
                version="1.0.0",
                dependencies=[],
            )

        super().__init__(metadata=metadata)
        self._status_data = None
        self._last_update = None

    def render(self, context: RenderContext | None = None) -> Any:
        """统一渲染接口"""
        if context is not None:
            return self._render_with_context(context)
        return self._render_legacy()

    def _render_with_context(self, context: RenderContext) -> Any:
        """使用上下文渲染（统一架构）"""
        try:
            # 可以根据上下文信息调整渲染行为
            self.logger.info(f"使用上下文渲染数据目录状态组件: {context.page_name}")
            self._render_catalog_status()
            return {"status": "success", "component": "catalog_data_status_display"}
        except Exception as e:
            self.logger.error(f"上下文渲染失败: {e}")
            st.error(f"数据目录状态组件渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_legacy(self) -> Any:
        """传统渲染方法（向后兼容）"""
        try:
            self._render_catalog_status()
            return {"status": "success", "component": "catalog_data_status_display"}
        except Exception as e:
            self.logger.error(f"传统渲染失败: {e}")
            st.error(f"数据目录状态组件渲染失败: {e}")
            return {"status": "error", "error": str(e)}

    def _render_catalog_status(self) -> None:
        """渲染Catalog数据状态显示"""
        st.subheader("数据目录状态")

        # 获取状态数据
        status_data = self._get_status_data()

        if not status_data:
            st.warning("暂无数据状态信息")
            return

        # 显示总体状态
        self._render_overall_status(status_data)

        # 显示数据源状态
        self._render_data_sources_status(status_data)

        # 显示质量指标
        self._render_quality_metrics(status_data)

        # 显示更新历史
        self._render_update_history(status_data)

    def _get_status_data(self) -> dict[str, Any] | None:
        """获取状态数据

        Returns:
            状态数据字典

        """
        # 这里应该从实际的数据服务获取状态
        # 目前返回模拟数据
        return {
            "overall_status": "healthy",
            "total_sources": 15,
            "active_sources": 14,
            "failed_sources": 1,
            "last_update": datetime.now() - timedelta(minutes=5),
            "data_sources": [
                {
                    "name": "股票基础数据",
                    "status": "active",
                    "last_update": datetime.now() - timedelta(minutes=2),
                    "record_count": 4500,
                    "quality_score": 0.98,
                },
                {
                    "name": "财务数据",
                    "status": "active",
                    "last_update": datetime.now() - timedelta(minutes=5),
                    "record_count": 12000,
                    "quality_score": 0.95,
                },
                {
                    "name": "行情数据",
                    "status": "failed",
                    "last_update": datetime.now() - timedelta(hours=2),
                    "record_count": 0,
                    "quality_score": 0.0,
                    "error": "连接超时",
                },
            ],
            "quality_metrics": {
                "completeness": 0.96,
                "accuracy": 0.98,
                "timeliness": 0.94,
                "consistency": 0.97,
            },
        }

    def _render_overall_status(self, status_data: dict[str, Any]):
        """渲染总体状态

        Args:
            status_data: 状态数据

        """
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            status = status_data.get("overall_status", "unknown")
            st.metric(
                "总体状态",
                status.upper(),
                delta=None,
            )

        with col2:
            st.metric(
                "数据源总数",
                status_data.get("total_sources", 0),
            )

        with col3:
            st.metric(
                "活跃数据源",
                status_data.get("active_sources", 0),
            )

        with col4:
            failed_count = status_data.get("failed_sources", 0)
            st.metric(
                "异常数据源",
                failed_count,
                delta=f"-{failed_count}" if failed_count > 0 else None,
            )

    def _render_data_sources_status(self, status_data: dict[str, Any]):
        """渲染数据源状态

        Args:
            status_data: 状态数据

        """
        st.subheader("数据源状态详情")

        sources = status_data.get("data_sources", [])
        if not sources:
            st.info("暂无数据源信息")
            return

        # 创建数据源状态表格
        source_df = pd.DataFrame(
            [
                {
                    "数据源": source["name"],
                    "状态": "✅ 正常" if source["status"] == "active" else "❌ 异常",
                    "最后更新": source["last_update"].strftime("%Y-%m-%d %H:%M:%S"),
                    "记录数": f"{source['record_count']:,}",
                    "质量评分": f"{source['quality_score']:.2%}",
                    "备注": source.get("error", ""),
                }
                for source in sources
            ]
        )

        st.dataframe(
            source_df,
            use_container_width=True,
            hide_index=True,
        )

    def _render_quality_metrics(self, status_data: dict[str, Any]):
        """渲染质量指标

        Args:
            status_data: 状态数据

        """
        st.subheader("数据质量指标")

        metrics = status_data.get("quality_metrics", {})
        if not metrics:
            st.info("暂无质量指标数据")
            return

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            completeness = metrics.get("completeness", 0)
            st.metric(
                "完整性",
                f"{completeness:.1%}",
                delta=f"{(completeness - 0.95):.1%}" if completeness != 0 else None,
            )

        with col2:
            accuracy = metrics.get("accuracy", 0)
            st.metric(
                "准确性",
                f"{accuracy:.1%}",
                delta=f"{(accuracy - 0.95):.1%}" if accuracy != 0 else None,
            )

        with col3:
            timeliness = metrics.get("timeliness", 0)
            st.metric(
                "及时性",
                f"{timeliness:.1%}",
                delta=f"{(timeliness - 0.95):.1%}" if timeliness != 0 else None,
            )

        with col4:
            consistency = metrics.get("consistency", 0)
            st.metric(
                "一致性",
                f"{consistency:.1%}",
                delta=f"{(consistency - 0.95):.1%}" if consistency != 0 else None,
            )

    def _render_update_history(self, status_data: dict[str, Any]):
        """渲染更新历史

        Args:
            status_data: 状态数据

        """
        st.subheader("更新历史")

        last_update = status_data.get("last_update")
        if last_update:
            st.info(f"最后更新时间: {last_update.strftime('%Y-%m-%d %H:%M:%S')}")

        # 这里可以添加更详细的更新历史记录
        with st.expander("查看详细更新历史"):
            st.write("更新历史功能开发中...")

    def refresh_data(self):
        """刷新状态数据"""
        self._status_data = None
        self._last_update = None
        self.force_refresh()

    def get_status_summary(self) -> dict[str, Any]:
        """获取状态摘要

        Returns:
            状态摘要字典

        """
        status_data = self._get_status_data()
        if not status_data:
            return {}

        return {
            "overall_status": status_data.get("overall_status"),
            "total_sources": status_data.get("total_sources", 0),
            "active_sources": status_data.get("active_sources", 0),
            "failed_sources": status_data.get("failed_sources", 0),
            "last_update": status_data.get("last_update"),
        }
