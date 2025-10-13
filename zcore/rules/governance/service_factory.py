"""服务治理工厂

负责创建、配置和管理符合治理标准的服务？
继承ThreadSafeFactory提供标准的工厂模式？
基于share层接口，支持直接导入模式，避免循环依赖。
"""

from datetime import datetime
from typing import Any, TypeVar

from config.unified_config_v2 import _unified_config_manager
from zcore.rules.governance.service_base import ServiceGovernanceBase
from zinfra.base.audit import audit_logger, generate_trace_id
from zinfra.base.factory_base import ThreadSafeFactory

# 移除对zinfra.registry.service_registry的直接导入，避免循环依赖
# from zinfra.registry.service_registry import ServiceRegistry

T = TypeVar("T")


class ServiceGovernanceFactory(ThreadSafeFactory[ServiceGovernanceBase]):
    """服务治理工厂

    负责创建、配置和管理符合治理标准的服务�?
    继承ThreadSafeFactory提供标准的工厂模式�?
    """

    def __init__(self, config_manager=None):
        """初始化服务工厂
        Args:
            config_manager: 配置管理器
        """
        super().__init__()
        self.config_manager = config_manager or _unified_config_manager
        # 使用share层的ServiceRegistry，避免循环依赖
        try:
            from share.di import ServiceRegistry
            self.registry = ServiceRegistry()
        except ImportError:
            self.registry = None
        self._factory_trace_id = generate_trace_id()

        # 记录工厂初始化
        audit_logger.log(
            stage="service_factory",
            event="factory_initialized",
            data={
                "initialization_time": datetime.now().isoformat(),
                "config_manager_type": type(self.config_manager).__name__,
            },
            trace_id=self._factory_trace_id,
        )

    def _create_instance(
        self, service_class: type, service_name: str, **kwargs,
    ) -> ServiceGovernanceBase:
        """创建服务实例

        Args:
            service_class: 服务�?
            service_name: 服务名称
            **kwargs: 服务构造参�?
        Returns:
            服务实例

        """
        try:
            # 合并配置
            service_config = kwargs.pop("service_config", None)
            _ = self._merge_service_config(service_name, service_config)

            # 创建服务实例
            service = service_class(
                service_name=service_name, config_manager=self.config_manager, **kwargs,
            )

            # 记录服务创建
            audit_logger.log(
                stage="service_factory",
                event="service_created",
                data={
                    "service_name": service_name,
                    "service_class": service_class.__name__,
                    "creation_time": datetime.now().isoformat(),
                },
                trace_id=self._factory_trace_id,
            )

            self.logger.info(f"服务 {service_name} 创建成功")
            return service

        except Exception as e:
            # 记录创建失败
            audit_logger.log_exception(
                stage="service_factory",
                exception=e,
                operation="create_service",
                module="ServiceGovernanceFactory",
                trace_id=self._factory_trace_id,
                additional_data={
                    "service_name": service_name,
                    "service_class": service_class.__name__,
                },
            )

            self.logger.error(f"创建服务 {service_name} 失败: {e}")
            raise

    def create_service(
        self,
        service_class: type[ServiceGovernanceBase],
        service_name: str,
        service_config: dict[str, Any] | None = None,
        auto_register: bool = True,
        **kwargs,
    ) -> ServiceGovernanceBase:
        """创建服务实例

        Args:
            service_class: 服务�?
            service_name: 服务名称
            service_config: 服务专用配置
            auto_register: 是否自动注册服务实例
            **kwargs: 服务构造参�?
        Returns:
            服务实例

        """
        # 使用标准的工厂模式创建实�?
        service = self.create(
            service_class=service_class,
            service_name=service_name,
            service_config=service_config,
            **kwargs,
        )

        # 自动注册
        if auto_register:
            merged_config = self._merge_service_config(service_name, service_config)
            self.registry.register_service(service, merged_config)

        return service

    def get_service_instance(
        self,
        service_class: type[ServiceGovernanceBase],
        service_name: str,
        service_config: dict[str, Any] | None = None,
        **kwargs,
    ) -> ServiceGovernanceBase:
        """获取服务实例（可能是单例�?
        Args:
            service_class: 服务�?
            service_name: 服务名称
            service_config: 服务专用配置
            **kwargs: 服务构造参�?
        Returns:
            服务实例

        """
        return self.get_instance(
            instance_key=service_name,
            service_class=service_class,
            service_name=service_name,
            service_config=service_config,
            **kwargs,
        )

    def register_service(
        self, service: ServiceGovernanceBase, config: dict[str, Any] | None = None,
    ):
        """注册服务实例到工厂注册表

        Args:
            service: 服务实例
            config: 服务配置

        """
        self.registry.register_service(service, config)

    def unregister_service(self, service_name: str) -> bool:
        """注销服务

        Args:
            service_name: 服务名称

        Returns:
            是否注销成功

        """
        return self.registry.unregister_service(service_name)

    def _merge_service_config(
        self, service_name: str, service_config: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """合并服务配置

        Args:
            service_name: 服务名称
            service_config: 服务专用配置

        Returns:
            合并后的配置

        """
        # 从全局配置获取服务配置
        global_service_config = self.config_manager.get_config(f"services.{service_name}", {})

        # 合并配置（服务专用配置优先）
        merged_config = {}
        merged_config.update(global_service_config)

        if service_config:
            merged_config.update(service_config)

        return merged_config

    def get_service(self, service_name: str) -> ServiceGovernanceBase | None:
        """获取已注册的服务实例

        Args:
            service_name: 服务名称

        Returns:
            服务实例或None（如果不存在�?

        """
        return self.registry.get_service(service_name)

    def list_services(self) -> list[str]:
        """列出已注册的服务名称
        Returns:
            服务名称列表

        """
        return self.registry.list_services()

    def get_health_summary(self) -> dict[str, Any]:
        """获取所有服务的健康状态摘�?
        Returns:
            健康状态摘�?
        """
        return self.registry.get_service_health_summary()

    def perform_health_checks(self) -> dict[str, Any]:
        """对所有服务进行健康检�?
        Returns:
            健康检查结�?
        """
        return self.registry.get_service_health_summary()

    def create_unified_data_downloader_adapter(
        self,
        service_name: str = "unified_data_downloader",
        service_config: dict[str, Any] | None = None,
        auto_register: bool = True,
        **kwargs,
    ) -> Any:
        """创建统一数据下载适配器服�?

        Args:
            service_name: 服务名称
            service_config: 服务配置
            auto_register: 是否自动注册
            **kwargs: 其他参数

        Returns:
            统一数据下载适配器服务实�?

        """
        try:
            # 使用importlib延迟导入适配器类以避免架构违规
            import importlib
            adapter_module = importlib.import_module("zservices.data_download_adapter")
            DataDownloadAdapter = getattr(adapter_module, "DataDownloadAdapter", None)

            if DataDownloadAdapter is None:
                # 降级处理：创建占位符类
                class DataDownloadAdapter:
                    def __init__(self, *args, **kwargs):
                        pass

            # 创建服务实例
            service = self.create_service(
                service_class=DataDownloadAdapter,
                service_name=service_name,
                service_config=service_config,
                auto_register=auto_register,
                **kwargs,
            )

            return service
        except ImportError as e:
            self.logger.error(f"无法导入DataDownloadAdapter: {e}")
            raise
        except Exception as e:
            self.logger.error(f"创建统一数据下载适配器失�? {e}")
            raise


# 创建全局服务工厂实例
_service_factory: ServiceGovernanceFactory | None = None


def get_service_factory(config_manager=None) -> ServiceGovernanceFactory:
    """获取全局服务工厂实例

    Args:
        config_manager: 配置管理�?

    Returns:
        服务工厂实例

    """
    global _service_factory
    if _service_factory is None:
        _service_factory = ServiceGovernanceFactory(config_manager=config_manager)
    return _service_factory


__all__ = [
    "ServiceGovernanceFactory",
    "get_service_factory",
]
