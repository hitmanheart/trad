# File: bootstrap_app_services.py
# Purpose: Cross-layer composition root helpers (register zcore/zservices into primary DI container) without violating import-linter layer rules.
# NOTE: Keep this module outside layer packages (zui/zservices/zcore/zinfra) to avoid reverse-dependency contracts.

from __future__ import annotations

import logging
from typing import Any, cast

from zinfra.di.container import Container

logger = logging.getLogger(__name__)


def build_data_update_scheduler(*, config: object | None = None) -> object:
    """由组合根构造持有默认 MarketEnv judge 的正式 scheduler。"""
    from share.interfaces import IMarketEnvJudge
    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services
    from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler
    from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig

    container = get_container()
    bootstrap_services(container)
    return DataUpdateScheduler(
        config=cast(DataUpdateSchedulerConfig | None, config),
        market_env_judge=container.resolve(IMarketEnvJudge),
    )


def register_di_lifecycle_services(container: Container) -> None:
    """Register DI-owned lifecycle services and configure compatibility facades.

    This is the sole cross-layer registration point for the migration's settings
    and factory lifecycle boundaries. The configured facades never own or
    resolve instances themselves.
    """
    from share.contracts.symbol_service_contracts import IUnifiedSymbolService
    from share.interfaces import IAuditService, IIndicatorCalculator
    from share.interfaces.i_data_manager_factory import IDataManagerFactory
    from zcore.rules.governance.service_base import _AuditServiceLike
    from zinfra.base.audit import AuditService
    from zinfra.config.config_validator import (
        ConfigValidator,
        configure_config_validator,
    )
    from zinfra.config.data_type_config_manager import (
        DataTypeConfigManager,
        configure_data_type_config_manager,
    )
    from zinfra.di.container import LifecycleScope
    from zinfra.interfaces.i_data_operation_service import IDataOperationService
    from zinfra.persistence.unified_data_manager_factory import (
        UnifiedDataManagerFactory,
        configure_unified_data_manager_factory,
    )
    from zinfra.web_performance.di_lifecycle import configure_web_performance_container
    from zservices.accounting.account_snapshot_service import (
        AccountSnapshotService,
        configure_account_snapshot_service,
    )
    from zservices.accounting.seat_ledger_service import SeatLedgerService
    from zservices.data.data_baseline_service import (
        DataBaselineService,
        configure_data_baseline_service,
    )
    from zservices.data.data_download_web_service import (
        DataDownloadWebService,
        configure_web_service,
    )
    from zservices.data.data_operation_service import (
        DataOperationService,
        configure_data_operation_service,
    )
    from zservices.data.download_facade import configure_unified_data_download_service
    from zservices.data.gap_analysis_service import (
        GapAnalysisService,
        configure_gap_analysis_service,
    )
    from zservices.data.unified_data_status_service import (
        UnifiedDataStatusService,
        configure_unified_data_status_service,
    )
    from zservices.data.unified_download_service import UnifiedDataDownloadService
    from zservices.data.unified_symbol_service import (
        UnifiedSymbolService,
        configure_unified_symbol_service,
    )
    from zservices.events.event_queue import EventQueue
    from zservices.events.unified_queue_processor import (
        UnifiedQueueProcessor,
        configure_unified_queue_processor,
    )
    from zservices.governance.service_factory import (
        SERVICE_GOVERNANCE_FACTORY_KEY,
        ServiceGovernanceFactory,
        configure_service_factory,
    )
    from zservices.notification_service import (
        NotificationService,
        configure_notification_service,
    )
    from zservices.services.background_service_manager import (
        BackgroundServiceManager,
        configure_background_service_manager,
    )
    from zservices.settings import (
        SETTINGS_DI_KEY,
        UnifiedSettings,
        build_unified_settings,
        configure_settings,
    )
    from zservices.trading.calendar_service import (
        TradingCalendarService,
        configure_calendar_service,
    )
    from zservices.trading.trade_gate_service import (
        TRADE_GATE_SERVICE_FACTORY_KEY,
        TradeGateServiceFactory,
        configure_trade_gate_service_factory,
    )
    from zservices.visualization.visualization_manager_factory import (
        VISUALIZATION_MANAGER_FACTORY_KEY,
        VisualizationManagerFactory,
        configure_visualization_manager_factory,
    )
    from zservices.visualization.visualization_service_factory import (
        VISUALIZATION_SERVICE_FACTORY_KEY,
        VisualizationServiceFactory,
        configure_visualization_service_factory,
    )

    if not container.is_registered(IAuditService):
        container.register_factory(
            IAuditService,
            lambda _container: AuditService(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(ConfigValidator):
        container.register_factory(
            ConfigValidator,
            lambda _container: ConfigValidator(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(DataTypeConfigManager):
        container.register_factory(
            DataTypeConfigManager,
            lambda _container: DataTypeConfigManager(),
            scope=LifecycleScope.SINGLETON,
        )
    audit_service = cast(_AuditServiceLike, container.resolve(IAuditService))

    if not container.is_registered(SETTINGS_DI_KEY):
        container.register_factory(
            SETTINGS_DI_KEY,
            lambda _container: build_unified_settings(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(IDataOperationService):
        container.register_factory(
            IDataOperationService,
            lambda _container: DataOperationService(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(IUnifiedSymbolService):
        container.register_factory(
            IUnifiedSymbolService,
            lambda _container: UnifiedSymbolService(name="unified_symbol_service"),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(SeatLedgerService):
        container.register_factory(
            SeatLedgerService,
            lambda _container: SeatLedgerService(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(AccountSnapshotService):
        container.register_factory(
            AccountSnapshotService,
            lambda current_container: AccountSnapshotService(
                seat_ledger_service=current_container.resolve(SeatLedgerService)
            ),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(TradingCalendarService):
        container.register_factory(
            TradingCalendarService,
            lambda _container: TradingCalendarService(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(UnifiedDataManagerFactory):
        container.register_factory(
            UnifiedDataManagerFactory,
            lambda current_container: UnifiedDataManagerFactory(
                indicator_calculator=current_container.try_resolve(IIndicatorCalculator)
            ),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(BackgroundServiceManager):
        container.register_factory(
            BackgroundServiceManager,
            lambda _container: BackgroundServiceManager(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(UnifiedQueueProcessor):
        container.register_factory(
            UnifiedQueueProcessor,
            lambda _container: UnifiedQueueProcessor(event_queue=EventQueue()),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(DataBaselineService):
        container.register_factory(
            DataBaselineService,
            lambda _container: DataBaselineService(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(GapAnalysisService):
        def create_gap_analysis_service(_container: Container) -> GapAnalysisService:
            service = GapAnalysisService(
                data_baseline_service=_container.resolve(DataBaselineService)
            )
            try:
                if not service.is_started:
                    service.start()
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
                # Preserve the legacy facade's recoverable startup semantics.
                pass
            return service

        container.register_factory(
            GapAnalysisService,
            create_gap_analysis_service,
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(UnifiedDataStatusService):
        container.register_factory(
            UnifiedDataStatusService,
            lambda current_container: UnifiedDataStatusService(
                gap_analysis_service=current_container.resolve(GapAnalysisService)
            ),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(UnifiedDataDownloadService):
        container.register_factory(
            UnifiedDataDownloadService,
            lambda current_container: UnifiedDataDownloadService(
                enable_task_management=True,
                enable_progress_tracking=True,
                gap_analysis_service=current_container.resolve(GapAnalysisService),
            ),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(DataDownloadWebService):
        container.register_factory(
            DataDownloadWebService,
            lambda _container: DataDownloadWebService(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(NotificationService):
        container.register_factory(
            NotificationService,
            lambda _container: NotificationService(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(SERVICE_GOVERNANCE_FACTORY_KEY):
        container.register_factory(
            SERVICE_GOVERNANCE_FACTORY_KEY,
            lambda _container: ServiceGovernanceFactory(),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(VISUALIZATION_SERVICE_FACTORY_KEY):
        container.register_factory(
            VISUALIZATION_SERVICE_FACTORY_KEY,
            lambda _container: VisualizationServiceFactory(audit_service=audit_service),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(VISUALIZATION_MANAGER_FACTORY_KEY):
        container.register_factory(
            VISUALIZATION_MANAGER_FACTORY_KEY,
            lambda _container: VisualizationManagerFactory(audit_service=audit_service),
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(TRADE_GATE_SERVICE_FACTORY_KEY):
        container.register_factory(
            TRADE_GATE_SERVICE_FACTORY_KEY,
            lambda _container: TradeGateServiceFactory(),
            scope=LifecycleScope.SINGLETON,
        )

    configure_settings(cast(UnifiedSettings, container.resolve(SETTINGS_DI_KEY)))
    configure_config_validator(
        lambda: container.resolve(ConfigValidator)
    )
    configure_data_type_config_manager(
        lambda: container.resolve(DataTypeConfigManager)
    )
    configure_unified_data_manager_factory(
        lambda: cast(IDataManagerFactory, container.resolve(UnifiedDataManagerFactory))
    )
    configure_web_performance_container(lambda: container)
    configure_data_operation_service(
        lambda: cast(DataOperationService, container.resolve(IDataOperationService))
    )
    configure_unified_symbol_service(
        lambda: container.resolve(IUnifiedSymbolService)
    )
    configure_data_baseline_service(lambda: container.resolve(DataBaselineService))
    configure_account_snapshot_service(lambda: container.resolve(AccountSnapshotService))
    configure_calendar_service(lambda: container.resolve(TradingCalendarService))
    configure_gap_analysis_service(
        lambda: container.resolve(GapAnalysisService)
    )
    configure_unified_data_status_service(
        lambda: container.resolve(UnifiedDataStatusService)
    )
    configure_unified_data_download_service(
        lambda: container.resolve(UnifiedDataDownloadService)
    )
    configure_web_service(lambda: container.resolve(DataDownloadWebService))
    configure_notification_service(
        lambda: container.resolve(NotificationService)
    )
    configure_background_service_manager(
        lambda: container.resolve(BackgroundServiceManager)
    )
    configure_unified_queue_processor(
        lambda: container.resolve(UnifiedQueueProcessor)
    )
    configure_service_factory(
        cast(ServiceGovernanceFactory, container.resolve(SERVICE_GOVERNANCE_FACTORY_KEY))
    )
    configure_visualization_service_factory(
        cast(VisualizationServiceFactory, container.resolve(VISUALIZATION_SERVICE_FACTORY_KEY))
    )
    configure_visualization_manager_factory(
        cast(VisualizationManagerFactory, container.resolve(VISUALIZATION_MANAGER_FACTORY_KEY))
    )
    configure_trade_gate_service_factory(
        cast(TradeGateServiceFactory, container.resolve(TRADE_GATE_SERVICE_FACTORY_KEY))
    )


def register_zoned_evolution_runner(container: Container) -> None:
    """Register the zoned evolution runner into the zinfra DI container.

    This must NOT live in zinfra because it needs to import zservices.
    """

    # Local imports to keep startup light and avoid circular import risks.
    from zinfra.di.container import LifecycleScope
    try:
        from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner
    except ModuleNotFoundError:
        logger.warning("跳过 zoned_evolution_runner 注册：旧 autogen 运行器已不在当前正式恢复基线中。")
        return

    def _create_runner():
        return ZonedEvolutionRunner()

    if not container.is_registered("zoned_evolution_runner"):
        container.register(
            "zoned_evolution_runner",
            _create_runner,
            scope=LifecycleScope.SINGLETON,
        )

def register_market_env_judge(container: Container) -> None:
    """Register MarketEnvJudge into the primary DI container (zinfra.di.container).

    约束：主 DI（SSOT）= zinfra.di.container.Container。
    """

    from share.interfaces import IMarketEnvJudge, IMarketEnvJudgeFactory
    from zinfra.di.container import LifecycleScope

    # 1) container: register canonical interface + a legacy string key.
    def _create_service():
        from zservices.market_env.market_env_judge_service import (
            MarketEnvJudgeService,
            ServiceConfig,
        )

        return MarketEnvJudgeService(config=ServiceConfig())

    def _factory(_c: object):  # noqa: ARG001
        return _create_service()

    # Interface registration (preferred).
    if not container.is_registered(IMarketEnvJudge):
        container.register_factory(
            IMarketEnvJudge,
            _factory,
            scope=LifecycleScope.SINGLETON,
        )
    if not container.is_registered(IMarketEnvJudgeFactory):
        container.register_factory(
            IMarketEnvJudgeFactory,
            lambda _c: __import__(
                "zservices.market_env.market_env_judge_service",
                fromlist=["MarketEnvJudgeFactory"],
            ).MarketEnvJudgeFactory(),
            scope=LifecycleScope.SINGLETON,
        )


def register_indicator_calculator(container: Container, config: dict[str, Any] | None = None) -> None:
    """Register `IIndicatorCalculator` factory into zinfra DI container.

    This keeps cross-layer indicator wiring in the composition root without letting zinfra import zcore.
    """

    # Canonical indicator calculators live under zcore.indicators.
    from zcore.indicators import CachedIndicatorCalculator, TechnicalIndicatorCalculator
    from zinfra.di.container import LifecycleScope

    indicator_config = config or {}
    cache_enabled = bool(indicator_config.get("cache_enabled", True))
    cache_ttl = int(indicator_config.get("cache_ttl", 3600))
    cache_dir = str(indicator_config.get("cache_dir", "cache/indicators"))

    def _factory(c: object):
        if hasattr(c, "try_resolve"):
            cache_manager = c.try_resolve("ICacheManager")
        else:
            cache_manager = None
        base_calc = TechnicalIndicatorCalculator(
            cache_dir=cache_dir,
            enable_cache=cache_enabled,
        )
        if cache_enabled and cache_manager is not None:
            return CachedIndicatorCalculator(
                base_calc,
                cache_manager=cache_manager,
                cache_ttl=cache_ttl,
                enable_cache=cache_enabled,
            )
        return base_calc

    from share.interfaces import IIndicatorCalculator

    # Canonical registration by interface type (preferred).
    if not container.is_registered(IIndicatorCalculator):
        container.register_factory(
            IIndicatorCalculator,
            _factory,
            scope=LifecycleScope.SINGLETON,
        )

    # String key registration (compat for legacy call sites).
    if not container.is_registered("IIndicatorCalculator"):
        container.register(
            "IIndicatorCalculator",
            lambda: container.resolve(IIndicatorCalculator),
            scope=LifecycleScope.SINGLETON,
        )


def register_zservices_adapters(container: Container) -> None:
    """在唯一跨层组合根注册 zservices adapter 实现。"""

    from share.interfaces import ICatalogService
    from zinfra.di.container import LifecycleScope
    from zservices.governance.interfaces import IServiceOrchestrator
    from zservices.monitoring.data_status_checker import DataStatusChecker

    def create_catalog_service() -> object | None:
        try:
            from zinfra.persistence.catalog_service import CatalogService

            catalog_service = CatalogService()
        except ImportError:
            return None
        try:
            from zservices.adapters import CatalogServiceImpl

            return CatalogServiceImpl(catalog_service=catalog_service)
        except ImportError:
            return catalog_service

    def create_data_integrity_service() -> object | None:
        try:
            from zinfra.persistence.data_integrity_service import DataIntegrityService
            from zservices.adapters import DataIntegrityServiceImpl
            from zservices.data.gap_analysis_service import GapAnalysisService

            return DataIntegrityServiceImpl(
                integrity_service=DataIntegrityService(
                    gap_analysis_provider=lambda: container.resolve(GapAnalysisService)
                )
            )
        except ImportError:
            return None

    def create_market_data_provider() -> object | None:
        try:
            from zservices.adapters import MarketDataProviderImpl

            return MarketDataProviderImpl()
        except ImportError:
            return None

    def create_validation_cache_manager() -> object | None:
        try:
            from zservices.adapters import ValidationCacheManagerImpl

            return ValidationCacheManagerImpl()
        except ImportError:
            return None

    def create_evolution_monitor() -> object | None:
        try:
            from zservices.governance.evolution_monitor_service import EvolutionMonitorService

            return EvolutionMonitorService()
        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
            return None

    def create_service_orchestrator() -> object:
        from zservices.governance.service_factory import resolve_service_factory
        from zservices.governance.service_orchestrator import ServiceOrchestrator

        return ServiceOrchestrator(service_factory=resolve_service_factory())

    def create_data_status_checker() -> object:
        return DataStatusChecker()

    for key, factory in (
        (ICatalogService, create_catalog_service),
        ("IDataIntegrityService", create_data_integrity_service),
        ("IMarketDataProvider", create_market_data_provider),
        ("IValidationCacheManager", create_validation_cache_manager),
        (IServiceOrchestrator, create_service_orchestrator),
        (DataStatusChecker, create_data_status_checker),
        ("evolution_monitor", create_evolution_monitor),
    ):
        if not container.is_registered(key):
            container.register(
                key,
                factory,
                scope=LifecycleScope.SINGLETON,
            )


def register_all_cross_layer_services(
    container: Container, *, indicator_config: dict[str, Any] | None = None
) -> None:
    """One-shot helper used by bootstraps/tests."""

    register_di_lifecycle_services(container)
    register_zservices_adapters(container)
    register_zoned_evolution_runner(container)
    register_market_env_judge(container)
    register_indicator_calculator(container, indicator_config)
