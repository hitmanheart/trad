"""可视化管理器模块

提供统一的可视化功能管理，包括服务管理、配置管理、组件协调等功能
"""

from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional, Union

from zinfra.base.unified_base_manager import UnifiedBaseManager

if TYPE_CHECKING:
    from zinfra.base.unified_base_manager import ConfigManagerProtocol, UnifiedBaseManager

    from .visualization_service import VisualizationService
else:
    from zinfra.base.unified_base_manager import ConfigManagerProtocol, UnifiedBaseManager
    VisualizationService = None
from zservices.visualization.visualization_service_factory import get_visualization_service


class VisualizationManager(UnifiedBaseManager):
    """可视化管理器

    继承自UnifiedBaseManager，提供统一的可视化功能管理，包括：
    - 可视化服务的生命周期管理
    - 配置统一管理和热更新
    - 组件协调和状态监控
    - 缓存管理和性能优化
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        config_manager: Union["ConfigManagerProtocol", None] = None,
        **kwargs: Any,
    ) -> None:
        """初始化可视化管理器
        Args:
            config: 直接配置字典
            config_manager: 配置管理器实例
            **kwargs: 其他初始化参数
        """
        super().__init__(
            manager_name="visualization_manager",
            config=config,
            config_manager=config_manager,
            **kwargs,
        )

        # 可视化服务实例
        self._visualization_service: VisualizationService | None = None

        # 组件状态跟踪
        self._component_status: dict[str, dict[str, Any]] = {}

        # 性能指标
        self._performance_metrics: dict[str, Any] = {
            "render_count": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "last_render_time": None,
            "average_render_time": 0.0,
        }

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置

        Returns:
            默认配置字典

        """
        return {
            "service": {
                "auto_start": True,
                "health_check_interval": 30,
                "max_retry_attempts": 3,
            },
            "components": {
                "evolution_visualization": {
                    "enabled": True,
                    "cache_size": 100,
                    "refresh_interval": 5,
                },
                "system_dashboard": {
                    "enabled": True,
                    "auto_refresh": True,
                    "refresh_interval": 10,
                },
            },
            "performance": {
                "enable_caching": True,
                "cache_ttl": 300,
                "max_concurrent_renders": 5,
                "render_timeout": 30,
            },
            "logging": {
                "level": "INFO",
                "enable_performance_logging": True,
                "log_render_details": False,
            },
        }

    def _initialize(self, **kwargs: Any) -> None:
        """执行可视化管理器特定的初始化

        Args:
            **kwargs: 初始化参数

        """
        try:
            # 初始化可视化服务
            self._initialize_visualization_service()

            # 初始化组件状态跟踪
            self._initialize_component_tracking()

            # 启动健康检查（如果配置启用）
            if self.get_config_value("service.auto_start", True):
                self._start_health_monitoring()

            self._logger.info(
                "可视化管理器初始化完成",
                extra={
                    "manager_name": self.manager_name,
                    "service_enabled": self._visualization_service is not None,
                    "components_count": len(self._component_status),
                },
            )

        except Exception as e:
            self._logger.error(f"可视化管理器初始化失败: {e}")
            raise

    def _initialize_visualization_service(self) -> None:
        """初始化可视化服务"""
        try:
            # 获取可视化服务实例
            self._visualization_service = get_visualization_service()

            if self._visualization_service:
                self._logger.info("可视化服务初始化成功")
            else:
                self._logger.warning("可视化服务初始化失败，服务实例为空")

        except Exception as e:
            self._logger.error(f"初始化可视化服务失败: {e}")
            raise

    def _initialize_component_tracking(self) -> None:
        """初始化组件状态跟踪"""
        components_config = self.get_config_value("components", {})

        for component_name, component_config in components_config.items():
            if component_config.get("enabled", True):
                self._component_status[component_name] = {
                    "enabled": True,
                    "status": "initialized",
                    "last_update": datetime.now(),
                    "error_count": 0,
                    "config": component_config,
                }

        self._logger.info(f"组件状态跟踪初始化完成，跟踪组件数: {len(self._component_status)}")

    def _start_health_monitoring(self) -> None:
        """启动健康监控"""
        # 这里可以启动后台健康检查任务
        # 由于是同步实现，暂时只记录日志
        self._logger.info("健康监控已启动")

    def get_visualization_service(self) -> Optional["VisualizationService"]:
        """获取可视化服务实例
        Returns:
            可视化服务实例,如果未初始化则返回None
        """
        return self._visualization_service

    def render_evolution_chart(
        self,
        data: dict[str, Any],
        chart_type: str = "timeline",
        **options: Any,
    ) -> Any | None:
        """渲染进化图表

        Args:
            data: 图表数据
            chart_type: 图表类型
            **options: 渲染选项

        Returns:
            渲染结果, 失败时返回None

        """
        if not self._visualization_service:
            self._logger.error("可视化服务未初始化")
            return None

        try:
            start_time = datetime.now()

            # 调用可视化服务渲染图表
            result = self._visualization_service.render_evolution_chart(
                data=data,
                chart_type=chart_type,
                **options,
            )

            # 更新性能指标
            self._update_performance_metrics(start_time)

            # 更新组件状态
            self._update_component_status("evolution_visualization", "success")

            return result

        except Exception as e:
            self._logger.error(f"渲染进化图表失败: {e}")
            self._update_component_status("evolution_visualization", "error", str(e))
            return None

    def render_system_dashboard(
        self,
        metrics: dict[str, Any],
        **options: Any,
    ) -> Any | None:
        """渲染系统仪表板
        Args:
            metrics: 系统指标数据
            **options: 渲染选项

        Returns:
            渲染结果, 失败时返回None

        """
        if not self._visualization_service:
            self._logger.error("可视化服务未初始化")
            return None

        try:
            start_time = datetime.now()

            # 调用可视化服务渲染仪表板
            result = self._visualization_service.render_system_dashboard(
                metrics=metrics,
                **options,
            )

            # 更新性能指标
            self._update_performance_metrics(start_time)

            # 更新组件状态
            self._update_component_status("system_dashboard", "success")

            return result

        except Exception as e:
            self._logger.error(f"渲染系统仪表板失败: {e}")
            self._update_component_status("system_dashboard", "error", str(e))
            return None

    def export_chart(
        self,
        chart_data: Any,
        export_format: str = "png",
        output_path: str | None = None,
    ) -> bool:
        """导出图表

        Args:
            chart_data: 图表数据
            export_format: 导出格式
            output_path: 输出路径

        Returns:
            导出是否成功

        """
        if not self._visualization_service:
            self._logger.error("可视化服务未初始化")
            return False

        try:
            result = self._visualization_service.export_chart(
                chart_data=chart_data,
                export_format=export_format,
                output_path=output_path,
            )
            # 确保返回bool类型
            return bool(result)

        except Exception as e:
            self._logger.error(f"导出图表失败: {e}")
            return False

    def clear_cache(self, cache_type: str | None = None) -> bool:
        """清理缓存

        Args:
            cache_type: 缓存类型, None表示清理所有缓存
        Returns:
            清理是否成功

        """
        if not self._visualization_service:
            self._logger.error("可视化服务未初始化")
            return False

        try:
            result = self._visualization_service.clear_cache(cache_type)

            if result:
                # 重置缓存相关的性能指标
                self._performance_metrics["cache_hits"] = 0
                self._performance_metrics["cache_misses"] = 0

            # 确保返回bool类型
            return bool(result)

        except Exception as e:
            self._logger.error(f"清理缓存失败: {e}")
            return False

    def get_service_status(self) -> dict[str, Any]:
        """获取服务状态

        Returns:
            dict: 服务状态信息

        """
        base_status = {
            "manager_initialized": self.is_initialized,
            "service_available": self._visualization_service is not None,
            "components": self._component_status.copy(),
            "performance_metrics": self._performance_metrics.copy(),
        }

        # 如果可视化服务可用, 获取其状态
        if self._visualization_service:
            try:
                service_status = self._visualization_service.get_service_status()
                base_status["service_status"] = service_status
            except Exception as e:
                self._logger.warning(f"获取可视化服务状态失败: {e}")
                base_status["service_status"] = {"error": str(e)}

        return base_status

    def _update_performance_metrics(self, start_time: datetime) -> None:
        """更新性能指标"""
        end_time = datetime.now()
        render_time = (end_time - start_time).total_seconds()

        self._performance_metrics["render_count"] += 1
        self._performance_metrics["last_render_time"] = render_time

        # 计算平均渲染时间
        current_avg = self._performance_metrics["average_render_time"]
        render_count = self._performance_metrics["render_count"]

        new_avg = ((current_avg * (render_count - 1)) + render_time) / render_count
        self._performance_metrics["average_render_time"] = new_avg

    def _update_component_status(
        self,
        component_name: str,
        status: str,
        error_message: str | None = None,
    ) -> None:
        """更新组件状态"""
        if component_name not in self._component_status:
            self._component_status[component_name] = {
                "enabled": True,
                "status": status,
                "last_update": datetime.now(),
                "error_count": 0,
                "config": {},
            }
        else:
            self._component_status[component_name]["status"] = status
            self._component_status[component_name]["last_update"] = datetime.now()

            if status == "error":
                self._component_status[component_name]["error_count"] += 1
                if error_message:
                    self._component_status[component_name]["last_error"] = error_message

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""
        # 验证必需的配置项
        required_keys = ["service_config", "visualization_config"]
        for key in required_keys:
            if key not in self._config:
                raise ValueError(f"缺少必需的配置项: {key}")

        # 验证服务配置
        service_config = self._config.get("service_config", {})
        if not isinstance(service_config.get("retry_attempts"), int):
            raise ValueError("service_config.retry_attempts 必须是整数")

        if service_config.get("retry_attempts", 0) < 0:
            raise ValueError("service_config.retry_attempts 必须大于等于0")

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新回调

        Args:
            config_updates: 更新的配置项

        """
        # 如果可视化配置更新，重新初始化可视化服务
        if "visualization_config" in config_updates:
            try:
                self._initialize_visualization_service()
                self.logger.info("可视化服务配置已更新并重新初始化")
            except Exception as e:
                self.logger.error(f"重新初始化可视化服务失败: {e}")

        # 如果性能监控配置更新，更新监控设置
        if "performance_monitoring" in config_updates:
            perf_config = config_updates["performance_monitoring"]
            if perf_config.get("enabled"):
                self.logger.info("性能监控已启用")
            else:
                self.logger.info("性能监控已禁用")

    def _perform_health_check(self) -> dict[str, Any]:
        """执行子类特定的健康检查

        Returns:
            dict: 健康检查结果字典

        """
        try:
            health_info = {
                "visualization_service_status": "unknown",
                "component_status": self._component_status.copy(),
                "performance_metrics": self._performance_metrics.copy(),
            }

            # 检查可视化服务状态
            if self._visualization_service:
                try:
                    service_health = self._visualization_service.check_health()
                    health_info["visualization_service_status"] = (
                        service_health.get("status", "unknown")
                    )
                    health_info["visualization_service_details"] = service_health
                except Exception as e:
                    health_info["visualization_service_status"] = "error"
                    health_info["visualization_service_error"] = str(e)
            else:
                health_info["visualization_service_status"] = "not_initialized"

            # 检查组件状态
            healthy_components = sum(1 for status in self._component_status.values()
                                   if status.get("status") == "healthy")
            total_components = len(self._component_status)

            if total_components == 0:
                health_info["overall_status"] = "no_components"
            elif healthy_components == total_components:
                health_info["overall_status"] = "healthy"
            elif healthy_components > 0:
                health_info["overall_status"] = "degraded"
            else:
                health_info["overall_status"] = "unhealthy"

            health_info["healthy_components_ratio"] = f"{healthy_components}/{total_components}"

            return health_info

        except Exception as e:
            return {
                "overall_status": "error",
                "error": str(e),
            }
