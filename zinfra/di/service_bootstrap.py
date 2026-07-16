"""Service bootstrap for centralized service registration."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zinfra.di.container import Container

# 导入LifecycleScope枚举
from zinfra.di.container import LifecycleScope


class ServiceBootstrap:
    """Centralized service registration and bootstrap."""

    def __init__(self, container: Container) -> None:
        """Initialize with DI container."""
        self.container = container

    def register_all_services(self) -> None:
        """Register all core services to DI container."""
        is_bootstrapped = getattr(self.container, "is_application_bootstrapped", None)
        if callable(is_bootstrapped) and is_bootstrapped() is True:
            return
        self._register_config_services()
        self._register_cache_services()
        self._register_data_services()
        self._register_business_services()
        self._register_system_services()
        self._register_ui_services()
        # 注册迁移后的核心服务
        self._register_migrated_services()
        # 新增：注册增强训练服务
        self._register_enhanced_training_services()
        # 新增：注册进化可视化服务
        self._register_evolution_visualization_services()
        # 新增：注册可视化服务
        self._register_visualization_services()
        # 新增：注册市场环境服务
        self._register_market_env_services()
        # 跨层装配（组合根）：zinfra 不直接依赖 zservices/zcore
        try:
            from bootstrap_app_services import (
                register_di_lifecycle_services,
                register_indicator_calculator,
                register_market_env_judge,
                register_zservices_adapters,
            )

            register_di_lifecycle_services(self.container)
            register_zservices_adapters(self.container)
            register_indicator_calculator(self.container, None)
            register_market_env_judge(self.container)
        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
            import logging

            logging.getLogger(__name__).error(
                "跨层组合根服务注册失败，拒绝以占位符继续初始化",
                exc_info=True,
            )
            raise
        mark_bootstrapped = getattr(self.container, "mark_application_bootstrapped", None)
        if callable(mark_bootstrapped):
            mark_bootstrapped()

    def register_migrated_services(self) -> None:
        """Register migrated services without running full bootstrap."""
        self._register_migrated_services()

    def _register_config_services(self) -> None:
        """Register configuration related services."""
        # 配置管理器
        from config.unified_config_v2 import _unified_config_manager
        from share.interfaces import IConfigManager
        from share.interfaces.i_logger import ILogger
        from zinfra.logging.log_config import LoggerService

        if not self.container.is_registered(ILogger):
            self.container.register(
                ILogger,
                LoggerService,
                scope=LifecycleScope.SINGLETON,
            )

        if not self.container.is_registered(IConfigManager):
            self.container.register(
                IConfigManager,
                lambda: _unified_config_manager,
                scope=LifecycleScope.SINGLETON,
            )

        # 数据类型配置管理器（如果存在）
        try:
            from zinfra.config.data_type_config_manager import resolve_data_type_config_manager

            if not self.container.is_registered("IDataTypeConfigManager"):
                self.container.register(
                    "IDataTypeConfigManager",
                    lambda: resolve_data_type_config_manager(container=self.container),
                    scope=LifecycleScope.SINGLETON,
                )
        except ImportError:
            pass

    def _register_cache_services(self) -> None:
        """Register cache related services."""
        try:
            from zinfra.persistence.cache_strategy_manager import (
                CacheLevel,
                CachePriority,
                CacheStrategy,
                UnifiedCacheManager,
            )

            # 创建默认缓存策略
            default_strategy = CacheStrategy(
                name="default_cache",
                ttl_seconds=3600,
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.MEDIUM,
                max_size=1000,
            )
            # 注册缓存管理器
            if not self.container.is_registered("ICacheManager"):
                self.container.register(
                    "ICacheManager",
                    lambda: UnifiedCacheManager(default_strategy),
                    scope=LifecycleScope.SINGLETON,
                )
        except ImportError:
            pass

    def _register_data_services(self) -> None:
        """Leave data-service ownership to explicit infrastructure or composition roots."""

    def _register_business_services(self) -> None:
        """Register business logic services."""

        # 业务服务通过延迟加载和字符串注册避免直接导入zservices
        # 这些服务将在实际需要时通过工厂函数动态加载
        # 占位符注册统一在 _register_data_services 完成。
        # 这里不再重复写同一批 IData* 占位，避免同文件双注册带来维护噪音和误判。

    def _register_migrated_services(self) -> None:
        """注册迁移后的核心服务
        使用Share层抽象接口注册服务，避免循环依赖。
        所有服务都通过接口抽象进行注册，具体实现由各层提供。
        """
        # 从Share层导入抽象接口，避免循环依赖
        try:
            from share.interfaces import (
                IAuditService,
                IModelArtifactStore,
                IModelEvaluator,
                INewsFeatureProvider,
            )

            # 审计服务：zinfra 可提供默认实现（不依赖 zservices/share.di）
            from zinfra.base.audit import AuditService

            if not self.container.is_registered(IAuditService):
                self.container.register(
                    IAuditService,
                    lambda: AuditService(),
                    scope=LifecycleScope.SINGLETON,
                )

            # IGapAnalysisService 只能由跨层组合根注册真实 singleton；
            # 此处不得写入 None 占位符以免遮蔽应用服务生命周期。

            # 模型产物存储：zinfra 可提供实现（不依赖 zservices）
            from zinfra.persistence.model_artifact_store import ModelArtifactStore

            if not self.container.is_registered(IModelArtifactStore):
                self.container.register(
                    IModelArtifactStore,
                    lambda: ModelArtifactStore(),
                    scope=LifecycleScope.SINGLETON,
                )

            # 训练域依赖的评估/新闻特征：zinfra 侧注册 fail-fast 占位符（避免静默降级）
            from zinfra.di.contract_placeholders import (
                MissingModelEvaluator,
                MissingNewsFeatureProvider,
            )

            if not self.container.is_registered(IModelEvaluator):
                self.container.register(
                    IModelEvaluator,
                    lambda: MissingModelEvaluator(),
                    scope=LifecycleScope.SINGLETON,
                )
            if not self.container.is_registered(INewsFeatureProvider):
                self.container.register(
                    INewsFeatureProvider,
                    lambda: MissingNewsFeatureProvider(),
                    scope=LifecycleScope.SINGLETON,
                )

        except ImportError as e:
            # 如果Share层接口不可用，记录警告但不中断启动
            import logging

            logger = logging.getLogger(__name__)
            logger.warning("Share层接口导入失败，跳过迁移服务注册: %s", e)

    def _register_enhanced_training_services(self) -> None:
        """Enhanced-training services are registered by their explicit owner."""

    def _register_evolution_visualization_services(self) -> None:
        """Evolution visualization services are registered by their explicit owner."""

    def _register_visualization_services(self) -> None:
        """Visualization services are registered by their explicit owner."""

    def _register_market_env_services(self) -> None:
        """MarketEnv services are registered by the cross-layer composition root."""

    def _register_system_services(self) -> None:
        """Register system services."""
        # 系统服务通过延迟加载和字符串注册避免直接依赖zservices
        # 这些服务将在实际需要时通过工厂函数动态加载
        pass

    def _register_ui_services(self) -> None:
        """Register UI services."""
        # UI服务通过延迟加载和字符串注册避免直接依赖zservices
        # 这些服务将在实际需要时通过工厂函数动态加载
        pass

    def bootstrap(self) -> None:
        """执行服务引导启动流程"""
        # 注册所有服务
        self.register_all_services()

        # 验证容器配置
        self._validate_container_configuration()

        # 记录启动日志
        import logging

        logger = logging.getLogger(__name__)
        logger.info("ServiceBootstrap启动完成，所有服务已注册")

    def _validate_container_configuration(self) -> None:
        """验证容器配置"""
        # 检查关键服务是否已注册
        from share.interfaces import IConfigManager

        required_services: list[type[object] | str] = [
            IConfigManager,
            "ICacheManager",
        ]

        missing_services = []
        for service_name in required_services:
            if hasattr(self.container, "has") and not self.container.has(service_name):
                missing_services.append(service_name)

        if missing_services:
            import logging

            logger = logging.getLogger(__name__)
            logger.warning("以下关键服务未注册: %s", missing_services)

    def get_service_registry_info(self) -> dict:
        """获取服务注册信息"""
        get_diagnostics = getattr(self.container, "get_diagnostics", None)
        if callable(get_diagnostics):
            diagnostics = get_diagnostics()
            return {
                "total_registered": diagnostics.get("registrations_count", 0),
                "services": diagnostics.get("registration_keys", []),
            }

        get_registrations = getattr(self.container, "get_registrations", None)
        if callable(get_registrations):
            registrations = get_registrations()
            return {
                "total_registered": len(registrations),
                "services": [reg.get("interface") for reg in registrations],
            }

        return {
            "total_registered": 0,
            "services": [],
        }


def bootstrap_services(container: Container) -> None:
    """Bootstrap all services in the container."""
    bootstrap = ServiceBootstrap(container)
    bootstrap.register_all_services()


def get_bootstrap_instance() -> ServiceBootstrap:
    """Get a bootstrap instance with default container."""
    from zinfra.di.bootstrap import get_container

    return ServiceBootstrap(get_container())
