#!/usr/bin/env python3
"""可视化服务类

提供统一的可视化功能接口，继�?ServiceGovernanceBase 基类�?支持多种可视化类型和配置驱动的图表生成�?
核心功能:
1. 进化可视化服�?2. 系统可视化服�?
3. 图表配置管理
4. 可视化数据处�?5. 导出和缓存功�?
"""

from datetime import datetime
from typing import TYPE_CHECKING, Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

if TYPE_CHECKING:
    from zcore.rules.governance.service_base import ServiceGovernanceBase, ServiceHealthStatus
else:
    from zcore.rules.governance.service_base import ServiceGovernanceBase, ServiceHealthStatus

from zinfra.base.audit import generate_trace_id
from zinfra.logging import get_logger

logger = get_logger(__name__)


class VisualizationService(ServiceGovernanceBase):
    """可视化服务类

    继承 ServiceGovernanceBase，提供统一的可视化功能。
    支持进化可视化、系统可视化等多种图表类型。
    """

    def __init__(
        self,
        service_name: str = "visualization_service",
        config_manager: Any = None,
        **kwargs: Any,
    ) -> None:
        """初始化可视化服务

        Args:
            service_name: 服务名称
            config_manager: 配置管理器实例
            **kwargs: 额外的初始化参数

        """
        super().__init__(service_name, config_manager)

        # 可视化配置
        self._viz_config: dict[str, Any] | None = None
        self._chart_cache: dict[str, Any] = {}
        self._cache_ttl = 30  # 默认缓存30秒

        # 初始化状态
        self._components_loaded = False
        self._theme_applied = False

        # 审计初始化
        self.audit_operation(
            operation="visualization_service_init",
            result="success",
            data={
                "service_name": service_name,
                "init_time": datetime.now().isoformat(),
                "kwargs": list(kwargs.keys()) if kwargs else [],
            },
        )

    def _initialize_service(self) -> bool:
        """初始化可视化服务的具体逻辑

        Returns:
            bool: 初始化是否成功

        """
        try:
            # 加载可视化配置
            self._load_visualization_config()

            # 初始化组件
            self._initialize_components()

            # 应用主题配置
            self._apply_theme_config()

            # 设置健康状态
            self._health_status = ServiceHealthStatus.HEALTHY

            self.logger.info(
                f"可视化服务初始化成功: {self.service_name}",
                extra={
                    "trace_id": self._init_trace_id,
                    "components_loaded": self._components_loaded,
                    "theme_applied": self._theme_applied,
                },
            )

            return True

        except Exception as e:
            self._health_status = ServiceHealthStatus.UNHEALTHY
            self.logger.error(f"可视化服务初始化失败: {e}")
            self.audit_exception("visualization_service_init", e)
            return False

    def _load_visualization_config(self) -> None:
        """加载可视化配置"""
        try:
            self._viz_config = self.get_config_value("visualization", {})

            # 更新缓存TTL
            if self._viz_config is not None:
                cache_config = (
                    self._viz_config
                    .get("evolution_visualization", {})
                    .get("cache_config", {})
                )
                self._cache_ttl = cache_config.get("ttl_seconds", 30)

            self.logger.debug(f"可视化配置加载成功,缓存TTL: {self._cache_ttl}秒")

        except Exception as e:
            self.logger.warning(f"加载可视化配置失败，使用默认配置: {e}")
            self._viz_config = {}

    def _initialize_components(self) -> None:
        """初始化可视化组件"""
        try:
            # 这里可以初始化各种可视化组件
            # 例如：图表渲染器、数据处理器等
            self._components_loaded = True
            self.logger.debug("可视化组件初始化完成")

        except Exception as e:
            self.logger.error(f"可视化组件初始化失败: {e}")
            self._components_loaded = False
            raise

    def _apply_theme_config(self) -> None:
        """应用主题配置"""
        try:
            if self._viz_config is not None:
                theme_config = self._viz_config.get("system_visualization", {}).get("theme", {})

                if theme_config:
                    # 应用主题配置到可视化组件
                    self._theme_applied = True
                    self.logger.debug("主题配置应用成功")
                else:
                    self.logger.debug("未找到主题配置，使用默认主题")
            else:
                self.logger.debug("未找到可视化配置，使用默认主题")

        except Exception as e:
            self.logger.warning(f"应用主题配置失败: {e}")
            self._theme_applied = False

    def render_evolution_chart(
        self,
        data: pd.DataFrame,
        chart_type: str = "line",
        **options: Any,
    ) -> go.Figure:
        """渲染进化图表

        Args:
            data: 图表数据
            chart_type: 图表类型 (line, bar, scatter等)
            **options: 图表选项

        Returns:
            go.Figure: Plotly图表对象

        """
        trace_id = generate_trace_id()

        try:
            # 检查缓存
            cache_key = f"evolution_{chart_type}_{hash(str(data.values.tobytes()))}"
            cached_chart = self._get_cached_chart(cache_key)
            if cached_chart:
                self.logger.debug(f"使用缓存的进化图表: {cache_key}")
                return cached_chart

            # 获取图表配置
            chart_config = {}
            if self._viz_config is not None:
                chart_config = (
                    self._viz_config
                    .get("evolution_visualization", {})
                    .get("chart_config", {})
                )

            # 创建图表
            fig = go.Figure()

            if chart_type == "line":
                fig.add_trace(go.Scatter(
                    x=data.index,
                    y=data.iloc[:, 0] if not data.empty else [],
                    mode="lines+markers",
                    name=data.columns[0] if not data.empty else "数据",
                ))
            elif chart_type == "bar":
                fig.add_trace(go.Bar(
                    x=data.index,
                    y=data.iloc[:, 0] if not data.empty else [],
                    name=data.columns[0] if not data.empty else "数据",
                ))

            # 应用配置
            fig.update_layout(
                height=chart_config.get("default_height", 400),
                title=options.get("title", "进化图表"),
                showlegend=options.get("show_legend", True),
            )

            # 缓存图表
            self._cache_chart(cache_key, fig)

            # 审计操作
            self.audit_operation(
                operation="render_evolution_chart",
                result="success",
                data={
                    "chart_type": chart_type,
                    "data_shape": data.shape if not data.empty else (0, 0),
                    "cache_key": cache_key,
                },
                trace_id=trace_id,
            )

            return fig

        except Exception as e:
            self.audit_exception("render_evolution_chart", e, trace_id=trace_id)
            # 返回空图表
            return go.Figure().add_annotation(
                text=f"图表渲染失败: {e!s}",
                xref="paper", yref="paper",
                x=0.5, y=0.5, showarrow=False,
            )

    def render_system_dashboard(self, metrics_data: dict[str, Any]) -> None:
        """渲染系统仪表盘

        Args:
            metrics_data: 系统指标数据

        """
        trace_id = generate_trace_id()

        try:
            # 获取布局配置
            layout_config = {}
            if self._viz_config is not None:
                layout_config = self._viz_config.get("system_visualization", {}).get("layout", {})

            # 创建仪表板布局
            col1, col2, col3 = st.columns(3)

            with col1:
                st.metric(
                    label="系统状态",
                    value=metrics_data.get("status", "未知"),
                    delta=metrics_data.get("status_change", ""),
                )

            with col2:
                st.metric(
                    label="活跃服务",
                    value=metrics_data.get("active_services", 0),
                    delta=metrics_data.get("service_change", 0),
                )

            with col3:
                st.metric(
                    label="系统负载",
                    value=f"{metrics_data.get('cpu_usage', 0):.1f}%",
                    delta=f"{metrics_data.get('load_change', 0):.1f}%",
                )

            # 审计操作
            self.audit_operation(
                operation="render_system_dashboard",
                result="success",
                data={
                    "metrics_count": len(metrics_data),
                    "layout_config": bool(layout_config),
                },
                trace_id=trace_id,
            )

        except Exception as e:
            self.audit_exception("render_system_dashboard", e, trace_id=trace_id)
            st.error(f"系统仪表板渲染失败: {e!s}")

    def export_chart(
        self,
        fig: go.Figure,
        filename: str,
        format_type: str = "png",
    ) -> bool:
        """导出图表

        Args:
            fig: Plotly图表对象
            filename: 文件名
            format: 导出格式 (png, svg, pdf, html)

        Returns:
            bool: 导出是否成功

        """
        trace_id = generate_trace_id()

        try:
            # 获取导出配置
            export_config = {}
            if self._viz_config is not None:
                export_config = (
                    self._viz_config
                    .get("evolution_visualization", {})
                    .get("export_config", {})
                )
            supported_formats = export_config.get(
                "supported_formats",
                ["png", "svg", "pdf", "html"],
            )

            if format_type not in supported_formats:
                raise ValueError(f"不支持的导出格式: {format_type}")

            # 执行导出
            if format_type == "html":
                fig.write_html(filename)
            elif format_type == "png":
                fig.write_image(filename, format="png")
            elif format_type == "svg":
                fig.write_image(filename, format="svg")
            elif format_type == "pdf":
                fig.write_image(filename, format="pdf")

            # 审计操作
            self.audit_operation(
                operation="export_chart",
                result="success",
                data={
                    "filename": filename,
                    "format": format_type,
                    "file_size": "unknown",  # 可以添加文件大小检查
                },
                trace_id=trace_id,
            )

            return True

        except Exception as e:
            self.audit_exception("export_chart", e, trace_id=trace_id)
            return False

    def _get_cached_chart(self, cache_key: str) -> go.Figure | None:
        """获取缓存的图表

        Args:
            cache_key: 缓存键

        Returns:
            go.Figure | None: 缓存的图表或None

        """
        if cache_key in self._chart_cache:
            cached_item = self._chart_cache[cache_key]
            # 检查缓存是否过期
            if (datetime.now() - cached_item["timestamp"]).seconds < self._cache_ttl:
                return cached_item["chart"]
            # 清除过期缓存
            del self._chart_cache[cache_key]
        return None

    def _cache_chart(self, cache_key: str, chart: go.Figure) -> None:
        """缓存图表

        Args:
            cache_key: 缓存键
            chart: 图表对象

        """
        self._chart_cache[cache_key] = {
            "chart": chart,
            "timestamp": datetime.now(),
        }

        # 限制缓存大小
        max_cache_size = 100  # 默认值
        if self._viz_config is not None:
            max_cache_size = (
                self._viz_config
                .get("evolution_visualization", {})
                .get("cache_config", {})
                .get("max_cache_size", 100)
            )
        if len(self._chart_cache) > max_cache_size:
            # 删除最旧的缓存项
            oldest_key = min(
                self._chart_cache.keys(),
                key=lambda k: self._chart_cache[k]["timestamp"],
            )
            del self._chart_cache[oldest_key]

    def clear_cache(self) -> None:
        """清除图表缓存"""
        self._chart_cache.clear()
        self.logger.info("图表缓存已清理")

        self.audit_operation(
            operation="clear_cache",
            result="success",
            data={"cache_cleared": True},
        )

    def get_service_status(self) -> dict[str, Any]:
        """获取服务状态信息

        Returns:
            dict: 服务状态信息

        """
        return {
            "service_name": self.service_name,
            "health_status": (
                self._health_status.value
                if hasattr(self._health_status, "value")
                else str(self._health_status)
            ),
            "initialized": self._initialized,
            "components_loaded": self._components_loaded,
            "theme_applied": self._theme_applied,
            "cache_size": len(self._chart_cache),
            "cache_ttl": self._cache_ttl,
            "start_time": self._service_start_time.isoformat(),
            "config_loaded": bool(self._viz_config),
        }

    def _perform_health_check(self) -> dict[str, Any]:
        """执行具体健康检查逻辑

        Returns:
            dict: 健康状态信息, 必须包含 'status' 字段

        """
        try:
            # 检查基本组件状态
            components_ok = self._components_loaded
            config_ok = bool(self._viz_config)
            cache_ok = isinstance(self._chart_cache, dict)

            # 检查依赖库是否可用
            dependencies_ok = True
            try:
                import pandas
                import plotly
                import streamlit
                # 验证导入的库可用
                _ = pandas.__version__
                _ = plotly.__version__
                _ = streamlit.__version__
            except ImportError:
                dependencies_ok = False

            # 综合判断健康状态
            if components_ok and config_ok and cache_ok and dependencies_ok:
                status = ServiceHealthStatus.HEALTHY
            elif config_ok and dependencies_ok:
                status = ServiceHealthStatus.DEGRADED
            else:
                status = ServiceHealthStatus.UNHEALTHY

            return {
                "status": status,
                "components_loaded": components_ok,
                "config_loaded": config_ok,
                "cache_available": cache_ok,
                "dependencies_available": dependencies_ok,
                "check_time": datetime.now().isoformat(),
            }
        except Exception as e:
            return {
                "status": ServiceHealthStatus.UNHEALTHY,
                "error": str(e),
                "check_time": datetime.now().isoformat(),
            }

    def _perform_shutdown(self) -> None:
        """执行具体关闭逻辑"""
        try:
            # 清理缓存
            if hasattr(self, "_chart_cache"):
                self._chart_cache.clear()

            # 重置状态标志
            self._components_loaded = False
            self._theme_applied = False

            # 记录关闭操作
            self.audit_operation(
                operation="service_shutdown",
                result="success",
                data={"shutdown_time": datetime.now().isoformat()},
            )
        except Exception as e:
            self.audit_exception(
                operation="service_shutdown",
                exception=e,
            )
            raise


__all__ = [
    "VisualizationService",
]
