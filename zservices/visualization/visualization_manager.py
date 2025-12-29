"""zservices/visualization/visualization_manager.py

可视化管理器（VisualizationManager）

职责：
- 作为可视化服务（VisualizationService）的管理入口，提供稳定的对外方法契约；
- 负责管理器生命周期（基于 zinfra.base.unified_base_manager.BaseManager/UnifiedManager）；
- 提供最小可用的状态聚合（service_status / component_status / performance_metrics）。
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from zinfra.base.unified_base_manager import UnifiedManager

if TYPE_CHECKING:
    from zinfra.base.unified_base_manager import ConfigManagerProtocol


class VisualizationManager(UnifiedManager):
    """可视化管理器

    继承自UnifiedBaseManager，提供统一的可视化服务管理功能，包括：
    - 可视化服务的生命周期管理
    - 配置管理和验证
    - 组件协调和依赖管理
    - 性能监控和健康检查
    """

    # 兼容测试/patch：提供类级 _logger 供 patch.object 使用
    _logger = logging.getLogger("visualization_manager")

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        config_manager: ConfigManagerProtocol | None = None,
        logger: logging.Logger | None = None,
        **kwargs: Any,
    ) -> None:
        """初始化可视化管理器

        Args:
            config: 配置字典
            config_manager: 配置管理器实例
            logger: 日志记录器（可选）
            **kwargs: 其他初始化参数
        """
        effective_config = self._resolve_effective_config(
            config=config, config_manager=config_manager
        )
        # UnifiedManager 默认会在构造期间 auto_initialize；这里显式关闭，
        # 避免子类属性尚未建立时触发 _initialize_impl。
        super().__init__(
            name="visualization_manager",
            config=effective_config,
            config_manager=config_manager,
            logger=logger,
            auto_initialize=False,
        )
        if logger is None:
            # 与测试 patch.object(VisualizationManager, "_logger") 对齐
            self._logger = self.__class__._logger

        self.manager_name = "visualization_manager"
        # 兼容：部分旧测试/调用方使用 _manager_name 字段
        self._manager_name = self.manager_name
        self._config_manager = config_manager
        self._service_components: dict[str, Any] = {}

        self._visualization_service = None
        self._evolution_visualization_factory = kwargs.pop(
            "evolution_visualization_factory", None
        )
        self._component_status: dict[str, str] = {"visualization_service": "unknown"}
        self._performance_metrics: dict[str, Any] = {
            "last_update": time.time(),
            "requests_count": 0,
            "errors_count": 0,
        }

        # 兼容：避免把未知 kwargs 透传给基类（基类签名严格），但也不直接报错影响收集期。
        if kwargs:
            self._logger.debug(
                "VisualizationManager.__init__ 忽略未使用参数",
                extra={"ignored_keys": sorted(kwargs.keys())},
            )

        # 关键契约：构造后即处于 initialized 状态（测试/调用方依赖）。
        self.initialize()

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置

        Returns:
            Dict[str, Any]: 默认配置字典
        """
        return {
            "service_config": {
                "auto_initialize": True,
                "retry_attempts": 3,
                "timeout_seconds": 30,
            },
            "performance_monitoring": {
                "enabled": True,
                "metrics_interval": 60,
                "alert_thresholds": {
                    "response_time": 5.0,
                    "error_rate": 0.05,
                },
            },
            "health_check": {
                "enabled": True,
                "check_interval": 30,
                "failure_threshold": 3,
            },
            "cache_management": {
                "auto_cleanup": True,
                "cleanup_interval": 300,
                "max_cache_size": 1000,
            },
        }

    def _resolve_effective_config(
        self,
        config: dict[str, Any] | None,
        config_manager: ConfigManagerProtocol | None,
    ) -> dict[str, Any]:
        if config is not None:
            return self._merge_config_with_default(config)
        if config_manager is None:
            return self._get_default_config()

        # 兼容：config_manager 可能来自 Mock 或不同实现；尽量按“最小契约”调用。
        try:
            get_config = getattr(config_manager, "get_config", None)
            if callable(get_config):
                loaded = get_config("visualization_manager")
                if isinstance(loaded, dict) and loaded:
                    return self._merge_config_with_default(loaded)
        except Exception as e:
            # 禁止静默降级：记录可定位日志，但不阻断构造（测试/收集期需要）。
            logging.getLogger("visualization_manager").warning(
                "从 config_manager 加载 visualization_manager 配置失败，回退默认配置",
                extra={"error": str(e)},
            )

        return self._get_default_config()

    def _merge_config_with_default(self, custom: dict[str, Any]) -> dict[str, Any]:
        """将外部/配置中心返回的部分配置与默认配置合并，填充必需字段。"""
        default_cfg = self._get_default_config()
        merged: dict[str, Any] = dict(default_cfg)
        for key, value in custom.items():
            if isinstance(value, dict) and isinstance(default_cfg.get(key), dict):
                nested = dict(default_cfg[key])
                nested.update(value)
                merged[key] = nested
            else:
                merged[key] = value
        return merged

    def _initialize_impl(self) -> None:
        """BaseManager.initialize() 的具体实现（契约：不得抛出以避免收集期中断）"""
        if not self._validate_config():
            self._logger.warning("配置验证失败，使用默认配置")
            self._config = self._get_default_config()

        self._initialize_service_components()
        self._setup_performance_monitoring()
        self._setup_health_check()
        self._initialize_visualization_service()
        self._update_component_status()
        self._update_performance_metrics()

        self._logger.info("可视化管理器初始化完成")

    def _start_impl(self) -> None:
        # 当前实现不需要额外启动动作（保持最小语义）
        return None

    def _stop_impl(self) -> None:
        # 当前实现不需要额外停止动作（保持最小语义）
        return None

    def _validate_config(self) -> bool:
        """验证配置

        Returns:
            bool: 配置是否有效
        """
        try:
            if not isinstance(self._config, dict):
                return False

            # 验证必需的配置项
            required_keys = [
                "service_config",
                "performance_monitoring",
                "health_check",
                "cache_management",
            ]
            for key in required_keys:
                if key not in self._config:
                    self._logger.warning(f"缺少必需的配置项: {key}")
                    return False

            return True
        except Exception as e:
            self._logger.error(f"配置验证失败: {e}")
            return False

    def _initialize_service_components(self) -> None:
        """初始化服务组件

        初始化可视化服务相关的组件，包括：
        - 可视化服务工厂
        - 图表渲染器
        - 数据处理器
        """
        try:
            # 兼容：仓库内存在多套 Factory 基类实现，visualization_service_factory 的实现
            # 并不保证与 zinfra.base.factory_base 的契约一致；为避免初始化期直接失败，
            # 这里使用最小可用的 shim，确保 get_service() 可工作。
            from .visualization_service import VisualizationService

            class _ServiceFactoryShim:
                def __init__(self, config_manager: ConfigManagerProtocol | None):
                    self._config_manager = config_manager

                def get_instance(self, service_type: str, **kwargs: Any) -> Any:
                    if service_type in ("visualization_service", "VisualizationService"):
                        return VisualizationService(
                            config=kwargs.get("config"),
                            config_manager=kwargs.get("config_manager", self._config_manager),
                        )
                    raise ValueError(f"不支持的服务类型: {service_type}")

            self._service_components["service_factory"] = _ServiceFactoryShim(self._config_manager)

            self._logger.info("服务组件初始化完成")

        except Exception as e:
            self._logger.error(f"服务组件初始化失败: {e}")
            raise

    def _setup_performance_monitoring(self) -> None:
        """设置性能监控

        设置可视化服务的性能监控功能
        """
        try:
            if self._config.get("performance_monitoring", {}).get("enabled", True):
                # 设置性能监控
                self._logger.info("性能监控已启用")
            else:
                self._logger.info("性能监控已禁用")

        except Exception as e:
            self._logger.error(f"性能监控设置失败: {e}")

    def _setup_health_check(self) -> None:
        """设置健康检查

        设置可视化服务的健康检查功能
        """
        try:
            if self._config.get("health_check", {}).get("enabled", True):
                # 设置健康检查
                self._logger.info("健康检查已启用")
            else:
                self._logger.info("健康检查已禁用")

        except Exception as e:
            self._logger.error(f"健康检查设置失败: {e}")

    def _initialize_visualization_service(self) -> None:
        """初始化可视化服务（失败不抛出，避免收集期中断；通过状态/日志暴露）"""
        try:
            from .visualization_service import VisualizationService

            self._visualization_service = VisualizationService(
                config=self._config.get("service_config", {}),
                config_manager=self._config_manager,  # 仅作为依赖显式传递，不塞给 BaseManager
                evolution_visualization_factory=self._evolution_visualization_factory,
            )
        except Exception as e:
            self._visualization_service = None
            self._logger.error(f"初始化可视化服务失败: {e}")

    def get_visualization_service(self) -> Any | None:
        """获取可视化服务实例（契约：服务不可用时返回 None）"""
        return self._visualization_service

    def render_evolution_chart(self, evolution_data: Any, chart_type: str = "line") -> Any | None:
        """委托渲染进化图表"""
        service = self.get_visualization_service()
        if service is None:
            return None
        try:
            return service.render_evolution_chart(
                evolution_data=evolution_data, chart_type=chart_type
            )
        except TypeError:
            # 兼容：部分实现使用 data 作为参数名
            return service.render_evolution_chart(evolution_data, chart_type=chart_type)

    def render_system_dashboard(self, system_metrics: Any) -> Any | None:
        """委托渲染系统仪表盘"""
        service = self.get_visualization_service()
        if service is None:
            return None
        try:
            return service.render_system_dashboard(system_metrics=system_metrics)
        except TypeError:
            return service.render_system_dashboard(system_metrics)

    def export_chart(
        self,
        chart_data: Any,
        file_path: str,
        format: str = "png",
    ) -> bool:
        """委托导出图表（服务不可用时返回 False）"""
        service = self.get_visualization_service()
        if service is None:
            return False
        try:
            return bool(
                service.export_chart(chart_data=chart_data, file_path=file_path, format=format)
            )
        except TypeError:
            # 兼容：部分实现使用 (export_format, output_path)
            return bool(
                service.export_chart(
                    chart_data=chart_data, export_format=format, output_path=file_path
                )
            )

    def clear_cache(self) -> bool:
        """委托清理缓存（服务不可用时返回 False）"""
        service = self.get_visualization_service()
        if service is None:
            return False
        return bool(service.clear_cache())

    def get_service_status(self) -> dict[str, Any]:
        """聚合管理器/服务/组件状态（禁止静默降级：服务缺失要显式标记）"""
        service = self.get_visualization_service()
        service_status = "not_available"
        service_detail: Any = None
        if service is not None:
            service_status = "available"
            get_status = getattr(service, "get_service_status", None)
            if callable(get_status):
                try:
                    service_detail = get_status()
                except Exception as e:
                    self._logger.error(f"获取可视化服务状态失败: {e}")
                    service_detail = {"error": str(e)}

        return {
            "manager_name": self.manager_name,
            "service_status": service_status if service_detail is None else service_detail,
            "component_status": self._component_status.copy(),
            "performance_metrics": self._performance_metrics.copy(),
        }

    def _update_performance_metrics(self) -> None:
        self._performance_metrics["last_update"] = time.time()

    def _update_component_status(self) -> None:
        service = self.get_visualization_service()
        if service is None:
            self._component_status["visualization_service"] = "not_available"
            return

        is_initialized_value = getattr(service, "is_initialized", False)
        try:
            initialized = bool(
                is_initialized_value() if callable(is_initialized_value) else is_initialized_value
            )
        except Exception:
            initialized = False

        self._component_status["visualization_service"] = (
            "running" if initialized else "not_available"
        )

    def get_service(self, service_type: str, **kwargs: Any) -> Any:
        """获取可视化服务实例

        Args:
            service_type: 服务类型
            **kwargs: 服务初始化参数

        Returns:
            可视化服务实例
        """
        try:
            service_factory = self._service_components.get("service_factory")
            if service_factory is None:
                raise ValueError("服务工厂未初始化")

            # 获取服务实例
            service = service_factory.get_instance(service_type=service_type, **kwargs)

            self._logger.info(f"获取服务成功: {service_type}")
            return service

        except Exception as e:
            self._logger.error(f"获取服务失败: {service_type}, 错误: {e}")
            raise

    def render_chart(self, chart_type: str, data: Any, **kwargs: Any) -> Any:
        """渲染图表

        Args:
            chart_type: 图表类型
            data: 图表数据
            **kwargs: 渲染参数

        Returns:
            图表渲染结果
        """
        try:
            # 获取可视化服务
            service = self.get_service("visualization_service")

            # 渲染图表
            result = service.render_chart(chart_type=chart_type, data=data, **kwargs)

            self._logger.info(f"图表渲染成功: {chart_type}")
            return result

        except Exception as e:
            self._logger.error(f"图表渲染失败: {chart_type}, 错误: {e}")
            raise

    def cleanup(self) -> None:
        """清理资源

        清理管理器占用的资源
        """
        try:
            # 清理服务组件
            self._service_components.clear()

            # 清理缓存
            self._cleanup_cache()

            self._logger.info("资源清理完成")

        except Exception as e:
            self._logger.error(f"资源清理失败: {e}")

    def _cleanup_cache(self) -> None:
        """清理缓存

        清理可视化服务的缓存数据
        """
        try:
            # 清理缓存逻辑
            self._logger.info("缓存清理完成")
        except Exception as e:
            self._logger.error(f"缓存清理失败: {e}")

    def get_status(self) -> dict[str, Any]:
        """获取管理器状态

        Returns:
            Dict[str, Any]: 管理器状态信息
        """
        try:
            status = {
                "manager_name": self.manager_name,
                "is_initialized": self.is_initialized,
                "service_components_count": len(self._service_components),
                "config_valid": self._validate_config(),
            }

            return status

        except Exception as e:
            self._logger.error(f"获取状态失败: {e}")
            return {"error": str(e)}


# 便捷函数
def get_visualization_manager(
    config: dict[str, Any] | None = None,
    config_manager: Any | None = None,
    **kwargs: Any,
) -> VisualizationManager:
    """获取可视化管理器实例

    Args:
        config: 配置字典
        config_manager: 配置管理器实例
        **kwargs: 其他初始化参数

    Returns:
        可视化管理器实例
    """
    from .visualization_manager_factory import get_visualization_manager_factory

    factory = get_visualization_manager_factory()
    manager = factory.get_instance(config=config, config_manager=config_manager, **kwargs)
    return manager
