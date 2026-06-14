"""Service bootstrap for centralized service registration."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zinfra.di.container import Container

# 导入LifecycleScope枚举
from zinfra.di.container import LifecycleScope


class ServiceBootstrap:
    """Centralized service registration and bootstrap."""

    def __init__(self, container: Container):
        """Initialize with DI container."""
        self.container = container

    def register_all_services(self) -> None:
        """Register all core services to DI container."""
        self._register_config_services()
        self._register_cache_services()
        self._register_data_services()
        self._register_business_services()
        self._register_system_services()
        self._register_ui_services()
        # 新增：注册从app_config迁移的服务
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
                register_market_env_judge,
                register_technical_indicators,
                register_zservices_adapters,
            )

            register_zservices_adapters(self.container)
            register_technical_indicators(self.container)
            register_market_env_judge(self.container)
        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
            # 启动期保持兼容：跨层服务不可用时不在此处中断
            pass

    def register_migrated_services(self) -> None:
        """Register services migrated from AppConfig without running full bootstrap."""
        self._register_migrated_services()

    def _register_config_services(self) -> None:
        """Register configuration related services."""
        # 配置管理器
        from config.unified_config_v2 import _unified_config_manager

        self.container.register(
            "IConfigManager",
            lambda: _unified_config_manager,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 数据类型配置管理器（如果存在）
        try:
            from zinfra.config.data_type_config_manager import DataTypeConfigManager

            self.container.register(
                "IDataTypeConfigManager",
                DataTypeConfigManager,
                scope=LifecycleScope.SINGLETON,
                allow_override=True,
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
            self.container.register(
                "ICacheManager",
                lambda: UnifiedCacheManager(default_strategy),
                scope=LifecycleScope.SINGLETON,
                allow_override=True,
            )
        except ImportError:
            pass

    def _register_data_services(self) -> None:
        """Register data related services."""
        # 数据管理器（如果存在）
        try:
            from zinfra.persistence.data_manager import DataManager

            self.container.register("IDataManager", DataManager, scope=LifecycleScope.SINGLETON)
        except ImportError:
            pass

        # 目录服务 - 占位符实现，实际注册由zservices层负责
        self.container.register(
            "ICatalogService",
            lambda: None,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 数据完整性服务 - 占位符实现，实际注册由zservices层负责
        self.container.register(
            "IDataIntegrityService",
            lambda: None,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 市场数据提供器 - 占位符实现，实际注册由zservices层负责
        self.container.register(
            "IMarketDataProvider",
            lambda: None,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 验证缓存管理器 - 占位符实现，实际注册由zservices层负责
        self.container.register(
            "IValidationCacheManager",
            lambda: None,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 指标计算器（如果存在）
        try:
            from zinfra.indicators.indicator_calculator import IndicatorCalculator

            self.container.register(
                "IIndicatorCalculator",
                IndicatorCalculator,
                scope=LifecycleScope.SINGLETON,
            )
        except ImportError:
            pass

        # 数据下载适配器（延迟导入，但不直接依赖zservices）
        def create_data_download_adapter():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IDataDownloadAdapter",
            create_data_download_adapter,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 数据状态检查器（延迟导入，但不直接依赖zservices）
        def create_data_status_checker():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IDataStatusChecker",
            create_data_status_checker,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 回测服务（延迟导入，但不直接依赖zservices）
        def create_backtest_service():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IBacktestService",
            create_backtest_service,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

    def _register_business_services(self) -> None:
        """Register business logic services."""

        # 业务服务通过延迟加载和字符串注册避免直接导入zservices
        # 这些服务将在实际需要时通过工厂函数动态加载
        # 数据下载适配器（占位符注册，由zservices层提供实现）
        def create_data_download_adapter():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IDataDownloadAdapter",
            create_data_download_adapter,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 数据状态检查器（占位符注册，由zservices层提供实现）
        def create_data_status_checker():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IDataStatusChecker",
            create_data_status_checker,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

        # 回测服务（占位符注册，由zservices层提供实现）
        def create_backtest_service():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IBacktestService",
            create_backtest_service,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

    def _register_migrated_services(self) -> None:
        """注册从app_config迁移的服务
        使用Share层抽象接口注册服务，避免循环依赖。
        所有服务都通过接口抽象进行注册，具体实现由各层提供。
        """
        # 从Share层导入抽象接口，避免循环依赖
        try:
            from share.interfaces import (
                IAuditService,
                ICommandBus,
                IGapAnalysisService,
                IIndicatorCalculator,
                IModelArtifactStore,
                IModelEvaluator,
                INewsFeatureProvider,
            )

            # 审计服务：zinfra 可提供默认实现（不依赖 zservices/share.di）
            from zinfra.adapters.audit_service_adapter import AuditServiceAdapter

            self.container.register(
                IAuditService,
                lambda: AuditServiceAdapter(),
                scope=LifecycleScope.SINGLETON,
                allow_override=True,
            )

            # 注册缺口分析服务接口（占位符，由zservices层提供实现）
            self.container.register(
                IGapAnalysisService,
                lambda: None,  # 占位符实现，由zservices层提供
                allow_override=True,
            )

            # 注册指标计算器接口（占位符，由zservices层提供实现）
            try:
                # 若上游（如 AppConfig/组合根）已注册真实实现，则不覆盖，避免把可用实现误替换为 None。
                is_registered = getattr(self.container, "is_registered", None)
                already = False
                if callable(is_registered):
                    try:
                        r = is_registered(IIndicatorCalculator)
                        already = bool(r) if isinstance(r, bool) else False
                    except (RuntimeError, TypeError, ValueError, AttributeError):
                        already = False
                if not already:
                    self.container.register(
                        IIndicatorCalculator,
                        lambda: None,  # 占位符实现，由zservices层提供
                        allow_override=False,
                    )
            except (RuntimeError, TypeError, ValueError, AttributeError):
                # best-effort placeholder; do not block bootstrap
                pass

            # 注册命令总线接口（占位符，由zservices层提供实现）
            self.container.register(
                ICommandBus,
                lambda: None,  # 占位符实现，由zservices层提供
                allow_override=True,
            )

            # 模型产物存储：zinfra 可提供实现（不依赖 zservices）
            from zinfra.persistence.model_artifact_store import ModelArtifactStore

            self.container.register(
                IModelArtifactStore,
                lambda: ModelArtifactStore(),
                scope=LifecycleScope.SINGLETON,
                allow_override=True,
            )

            # 训练域依赖的评估/新闻特征：zinfra 侧注册 fail-fast 占位符（避免静默降级）
            from zinfra.di.contract_placeholders import (
                MissingModelEvaluator,
                MissingNewsFeatureProvider,
            )

            self.container.register(
                IModelEvaluator,
                lambda: MissingModelEvaluator(),
                scope=LifecycleScope.SINGLETON,
                allow_override=True,
            )
            self.container.register(
                INewsFeatureProvider,
                lambda: MissingNewsFeatureProvider(),
                scope=LifecycleScope.SINGLETON,
                allow_override=True,
            )

        except ImportError as e:
            # 如果Share层接口不可用，记录警告但不中断启动
            import logging

            logger = logging.getLogger(__name__)
            logger.warning("Share层接口导入失败，跳过迁移服务注册: %s", e)

    def _register_enhanced_training_services(self) -> None:
        """注册增强训练相关服务"""
        # 增强训练服务通过接口抽象注册，避免直接依赖zservices
        try:
            from share.interfaces import IEnhancedTrainingService  # type: ignore[attr-defined]

            # 注册增强训练服务接口（占位符，由zservices层提供实现）
            self.container.register(
                IEnhancedTrainingService,
                lambda: None,  # 占位符实现，由zservices层提供
                allow_override=True,
            )

        except ImportError:
            # 如果接口不可用，跳过注册
            pass

    def _register_evolution_visualization_services(self) -> None:
        """注册进化可视化相关服务"""
        # 进化可视化服务通过接口抽象注册，避免直接依赖zservices
        try:
            from share.interfaces import (
                IEvolutionVisualizationService,
            )

            # 注册进化可视化服务接口（占位符，由zservices层提供实现）
            self.container.register(
                IEvolutionVisualizationService,
                lambda: None,  # 占位符实现，由zservices层提供
                allow_override=True,
            )

        except ImportError:
            # 如果接口不可用，跳过注册
            pass

    def _register_visualization_services(self) -> None:
        """注册可视化相关服务"""
        # 可视化服务通过接口抽象注册，避免直接依赖zservices
        try:
            from share.interfaces import IVisualizationService  # type: ignore[attr-defined]

            # 注册可视化服务接口（占位符，由zservices层提供实现）
            self.container.register(
                IVisualizationService,
                lambda: None,  # 占位符实现，由zservices层提供
                allow_override=True,
            )

        except ImportError:
            # 如果接口不可用，跳过注册
            pass

    def _register_market_env_services(self) -> None:
        """注册市场环境相关服务"""
        # 市场环境服务通过接口抽象注册，避免直接依赖zservices
        try:
            from share.interfaces import IMarketEnvJudge, IMarketEnvJudgeFactory

            # 注册市场环境判断器接口占位符，但不覆盖组合根已注册的真实实现。
            is_registered = getattr(self.container, "is_registered", None)
            already = False
            if callable(is_registered):
                try:
                    already = bool(is_registered(IMarketEnvJudge))
                except (RuntimeError, TypeError, ValueError, AttributeError):
                    already = False
            if not already:
                self.container.register(
                    IMarketEnvJudge,
                    lambda: None,  # 占位符实现，由zservices层提供
                    allow_override=False,
                )

            # 注册市场环境判断器工厂接口（占位符，由zservices层提供实现）
            self.container.register(
                IMarketEnvJudgeFactory,
                lambda: None,  # 占位符实现，由zservices层提供
                allow_override=True,
            )

        except ImportError:
            # 如果接口不可用，跳过注册
            pass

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
        required_services = [
            "IConfigManager",
            "ICacheManager",
            "IDataManager",
        ]

        missing_services = []
        for service_name in required_services:
            if hasattr(self.container, "has") and not self.container.has(service_name):  # type: ignore[arg-type]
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
    from zinfra.di.container import Container

    container = Container.get_instance()
    return ServiceBootstrap(container)
