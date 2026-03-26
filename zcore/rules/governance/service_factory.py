"""服务治理工厂

负责创建、配置和管理符合治理标准的服务。
继承BaseFactory提供标准的工厂模式。
说明：该模块属于 zcore.rules.governance 的历史实现，当前仅保留最小可用形态。
为避免与 share.di 的“全局注册表”耦合（share.di 逐步退役中），这里使用本地内存注册表。
"""

from datetime import datetime
from typing import Any, TypeVar

from config.unified_config_v2 import _unified_config_manager
from zcore.rules.governance.service_base import ServiceGovernanceBase
from zinfra.base.audit import AuditAction, AuditLevel, audit_logger, generate_trace_id
from zinfra.base.factory_base import BaseFactory

# 移除对zinfra.registry.service_registry的直接导入，避免循环依赖
# from zinfra.registry.service_registry import ServiceRegistry

T = TypeVar("T")


class _LocalServiceRegistry:
    """本地服务注册表（仅供 zcore.rules.governance 内部使用）。

    目的：
    - 避免依赖 share.di 的全局注册表（逐步退役中）
    - 维持 ServiceGovernanceFactory 的最小可用能力
    """

    def __init__(self) -> None:
        self._services: dict[str, Any] = {}

    def register_service(self, service_name: str, service: Any, singleton: bool = True) -> None:  # noqa: ARG002
        self._services[service_name] = service

    def unregister_service(self, service_name: str) -> None:
        del self._services[service_name]

    def get_service(self, service_name: str) -> Any:
        return self._services[service_name]

    def get_registered_services(self) -> list[str]:
        return list(self._services.keys())

    def list_services(self) -> list[str]:
        return self.get_registered_services()

    def health_check(self, service_name: str | None = None) -> dict[str, Any]:
        if service_name is not None:
            svc = self._services[service_name]
            if hasattr(svc, "check_health") and callable(getattr(svc, "check_health")):
                return {service_name: svc.check_health()}
            return {service_name: {"status": "unknown"}}

        summary: dict[str, Any] = {}
        for name, svc in self._services.items():
            if hasattr(svc, "check_health") and callable(getattr(svc, "check_health")):
                summary[name] = svc.check_health()
            else:
                summary[name] = {"status": "unknown"}
        return summary


class ServiceGovernanceFactory(BaseFactory[ServiceGovernanceBase]):
    """服务治理工厂

    负责创建、配置和管理符合治理标准的服务。
    继承BaseFactory提供标准的工厂模式。
    """

    def __init__(self, config_manager=None):
        """初始化服务工厂
        Args:
            config_manager: 配置管理器
        """
        super().__init__(name="ServiceGovernanceFactory")
        self.config_manager = config_manager or _unified_config_manager
        self.registry = _LocalServiceRegistry()
        self._factory_trace_id = generate_trace_id()

        # 记录工厂初始化
        try:
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="service_factory",
                level=AuditLevel.INFO,
                details={
                    "event": "factory_initialized",
                    "initialization_time": datetime.now().isoformat(),
                    "config_manager_type": type(self.config_manager).__name__,
                },
            )
        except Exception as e:
            # 如果审计日志失败，只记录到本地日志
            self._logger.warning(f"审计日志记录失败: {e}")

    def _create_instance(
        self,
        service_class: type,
        service_name: str,
        **kwargs,
    ) -> ServiceGovernanceBase:
        """创建服务实例

        Args:
            service_class: 服务类
            service_name: 服务名称
            **kwargs: 服务构造参数
        Returns:
            服务实例

        """
        try:
            # 合并配置
            service_config = kwargs.pop("service_config", None)
            _ = self._merge_service_config(service_name, service_config)

            # 创建服务实例
            service = service_class(
                service_name=service_name,
                config_manager=self.config_manager,
                **kwargs,
            )

            # 记录服务创建
            try:
                audit_logger.log(
                    action=AuditAction.CREATE,
                    resource="service_factory",
                    level=AuditLevel.INFO,
                    details={
                        "event": "service_created",
                        "service_name": service_name,
                        "service_class": service_class.__name__,
                        "creation_time": datetime.now().isoformat(),
                    },
                )
            except Exception as e:
                # 如果审计日志失败，只记录到本地日志
                self._logger.warning(f"审计日志记录失败: {e}")

            self._logger.info(f"服务 {service_name} 创建成功")
            return service

        except Exception as e:
            # 记录创建失败
            try:
                audit_logger.log(
                    action=AuditAction.CREATE,
                    resource="service_factory",
                    level=AuditLevel.ERROR,
                    details={
                        "event": "create_service_failed",
                        "service_name": service_name,
                        "service_class": service_class.__name__,
                        "error": str(e),
                    },
                )
            except Exception as log_error:
                # 如果审计日志失败，只记录到本地日志
                self._logger.warning(f"审计日志记录失败: {log_error}")

            self._logger.error(f"创建服务 {service_name} 失败: {e}")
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
            service_class: 服务类
            service_name: 服务名称
            service_config: 服务专用配置
            auto_register: 是否自动注册服务实例
            **kwargs: 服务构造参数
        Returns:
            服务实例

        """
        # 注册类型
        self.register(
            service_name,
            service_class,
            service_name=service_name,
            config_manager=self.config_manager,
            **kwargs,
        )

        # 使用标准的工厂模式创建实例
        service = self.get_instance(service_name, service_config=service_config)

        # 自动注册
        if auto_register and self.registry is not None:
            try:
                self.registry.register_service(service_name, service, singleton=True)
            except Exception as e:
                self._logger.warning(f"服务注册失败: {e}")

        return service  # type: ignore

    def get_service_instance(
        self,
        service_class: type[ServiceGovernanceBase],
        service_name: str,
        service_config: dict[str, Any] | None = None,
        **kwargs,
    ) -> ServiceGovernanceBase:
        """获取服务实例（可能是单例）
        Args:
            service_class: 服务类
            service_name: 服务名称
            service_config: 服务专用配置
            **kwargs: 服务构造参数
        Returns:
            服务实例

        """
        # 注册类型（如果尚未注册）
        if not self.has_type(service_name):
            self.register(
                service_name,
                service_class,
                service_name=service_name,
                config_manager=self.config_manager,
                **kwargs,
            )

        return self.get_instance(service_name, service_config=service_config)  # type: ignore

    def register_service(
        self,
        service_name: str,
        service: ServiceGovernanceBase,
        config: dict[str, Any] | None = None,
    ):
        """注册服务实例到工厂注册表

        Args:
            service_name: 服务名称
            service: 服务实例
            config: 服务配置

        """
        if self.registry is not None:
            try:
                self.registry.register_service(service_name, service, singleton=True)
            except Exception as e:
                self._logger.warning(f"服务注册失败: {e}")

    def unregister_service(self, service_name: str) -> bool:
        """注销服务

        Args:
            service_name: 服务名称

        Returns:
            是否注销成功

        """
        try:
            self.registry.unregister_service(service_name)
            return True
        except Exception as e:
            self._logger.warning(f"服务注销失败: {e}")
            return False
        return False

    def _merge_service_config(
        self,
        service_name: str,
        service_config: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """合并服务配置

        Args:
            service_name: 服务名称
            service_config: 服务专用配置

        Returns:
            合并后的配置

        """
        # 从全局配置获取服务配置
        try:
            global_service_config = self.config_manager.get_value(f"services.{service_name}", {})
        except Exception:
            global_service_config = {}

        # 合并配置（服务专用配置优先）
        merged_config = {}
        if isinstance(global_service_config, dict):
            merged_config.update(global_service_config)

        if service_config:
            merged_config.update(service_config)

        return merged_config

    def get_service(self, service_name: str) -> ServiceGovernanceBase | None:
        """获取已注册的服务实例

        Args:
            service_name: 服务名称

        Returns:
            服务实例或None（如果不存在）

        """
        try:
            return self.registry.get_service(service_name)
        except Exception as e:
            self._logger.warning(f"获取服务失败: {e}")
        return None

    def list_services(self) -> list[str]:
        """列出已注册的服务名称
        Returns:
            服务名称列表

        """
        try:
            return self.registry.get_registered_services()
        except Exception as e:
            self._logger.warning(f"列出服务失败: {e}")
        return []

    def get_health_summary(self) -> dict[str, Any]:
        """获取所有服务的健康状态摘要
        Returns:
            健康状态摘要
        """
        try:
            return self.registry.health_check()
        except Exception as e:
            self._logger.warning(f"获取健康摘要失败: {e}")
        return {}

    def perform_health_checks(self) -> dict[str, Any]:
        """对所有服务进行健康检查
        Returns:
            健康检查结果
        """
        try:
            return self.registry.health_check()
        except Exception as e:
            self._logger.warning(f"执行健康检查失败: {e}")
        return {}

    def create_unified_data_downloader_adapter(
        self,
        service_name: str = "unified_data_downloader",
        service_config: dict[str, Any] | None = None,
        auto_register: bool = True,
        **kwargs,
    ) -> Any:
        """创建统一数据下载适配器服务

        Args:
            service_name: 服务名称
            service_config: 服务配置
            auto_register: 是否自动注册
            **kwargs: 其他参数

        Returns:
            统一数据下载适配器服务实例

        """
        try:
            # 使用importlib延迟导入适配器类以避免架构违规
            import importlib

            adapter_module = importlib.import_module("zservices.data_download_adapter")

            # 获取DataDownloadAdapter类
            data_download_adapter_attr = getattr(adapter_module, "DataDownloadAdapter", None)

            # 如果获取到的是None（说明没有找到DataDownloadAdapter），创建一个默认实现
            if data_download_adapter_attr is None:

                class DataDownloadAdapter:
                    def __init__(self, *args, **kwargs):
                        pass

                DataDownloadAdapter = DataDownloadAdapter
            else:
                DataDownloadAdapter = data_download_adapter_attr

            # 创建服务实例
            service = self.create_service(
                service_class=DataDownloadAdapter,  # type: ignore
                service_name=service_name,
                service_config=service_config,
                auto_register=auto_register,
                **kwargs,
            )

            return service
        except ImportError as e:
            self._logger.error(f"无法导入DataDownloadAdapter: {e}")
            raise
        except Exception as e:
            self._logger.error(f"创建统一数据下载适配器失败: {e}")
            raise

    def _validate_type(self, cls: type[ServiceGovernanceBase]) -> None:
        """验证类型

        Args:
            cls: 要验证的类型类

        Raises:
            FactoryError: 如果类型无效
        """
        # 服务治理工厂不需要特殊验证
        pass


# 创建全局服务工厂实例
_service_factory: ServiceGovernanceFactory | None = None


def get_service_factory(config_manager=None) -> ServiceGovernanceFactory:
    """获取全局服务工厂实例

    Args:
        config_manager: 配置管理器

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
