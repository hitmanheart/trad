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

    def _register_config_services(self) -> None:
        """Register configuration related services."""
        # 配置管理器
        from config.unified_config_v2 import _unified_config_manager
        self.container.register(
            "IConfigManager", lambda: _unified_config_manager,
            scope=LifecycleScope.SINGLETON,
        )

        # 数据类型配置管理器（如果存在）
        try:
            from zinfra.config.data_type_config_manager import DataTypeConfigManager
            self.container.register(
                "IDataTypeConfigManager", DataTypeConfigManager,
                scope=LifecycleScope.SINGLETON,
            )
        except ImportError:
            pass

    def _register_cache_services(self) -> None:
        """Register cache related services."""
        try:
            from zinfra.cache.cache_manager import CacheManager
            self.container.register("ICacheManager", CacheManager, scope=LifecycleScope.SINGLETON)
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
            "ICatalogService", lambda: None,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 数据完整性服务 - 占位符实现，实际注册由zservices层负责
        self.container.register(
            "IDataIntegrityService", lambda: None,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 市场数据提供器 - 占位符实现，实际注册由zservices层负责
        self.container.register(
            "IMarketDataProvider", lambda: None,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 验证缓存管理器 - 占位符实现，实际注册由zservices层负责
        self.container.register(
            "IValidationCacheManager", lambda: None,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 指标计算器（如果存在）
        try:
            from zinfra.indicators.indicator_calculator import IndicatorCalculator
            self.container.register(
                "IIndicatorCalculator", IndicatorCalculator,
                scope=LifecycleScope.SINGLETON,
            )
        except ImportError:
            pass

        # 数据下载适配器（延迟导入，但不直接依赖zservices）
        def create_data_download_adapter():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IDataDownloadAdapter", create_data_download_adapter,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 数据状态检查器（延迟导入，但不直接依赖zservices）
        def create_data_status_checker():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IDataStatusChecker", create_data_status_checker,
            scope=LifecycleScope.SINGLETON,
        )

        # 回测服务（延迟导入，但不直接依赖zservices）
        def create_backtest_service():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IBacktestService", create_backtest_service,
            scope=LifecycleScope.SINGLETON,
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
            "IDataDownloadAdapter", create_data_download_adapter,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 数据状态检查器（占位符注册，由zservices层提供实现）
        def create_data_status_checker():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IDataStatusChecker", create_data_status_checker,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 回测服务（占位符注册，由zservices层提供实现）
        def create_backtest_service():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "IBacktestService", create_backtest_service,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

    def _register_migrated_services(self) -> None:
        """注册从app_config迁移的服务
        使用Share层抽象接口注册服务，避免循环依赖。
        所有服务都通过接口抽象进行注册，具体实现由各层提供。
        """
        # 从Share层导入抽象接口，避免循环依赖
        try:
            from share.interfaces import (
                ICommandBus,
                IDataAccessFacade,
                IGapAnalysisService,
                IIndicatorCalculator,
            )

            # 注册缺口分析服务接口（占位符，由zservices层提供实现）
            self.container.register(
                IGapAnalysisService,
                lambda: None,  # 占位符实现，由zservices层提供
                allow_override=True,
            )

            # 注册指标计算器接口（占位符，由zservices层提供实现）
            self.container.register(
                IIndicatorCalculator,
                lambda: None,  # 占位符实现，由zservices层提供
                allow_override=True,
            )

            # 注册命令总线服务接口（占位符，由zservices层提供实现）
            self.container.register(
                ICommandBus,
                lambda: None,  # 占位符实现，由zservices层提供
                allow_override=True,
            )

            # 注册数据访问门面接口（占位符，由zservices层提供实现）
            self.container.register(
                IDataAccessFacade,
                lambda: None,  # 占位符实现，由zservices层提供
                allow_override=True,
            )
        except ImportError:
            pass

        # 注册技术指标计算器接口已在上面完成，这里移除重复注册

    def _register_system_services(self) -> None:
        """Register system related services."""
        # 系统状态服务（占位符注册，由zservices层提供实现）
        def create_system_status():
            # 返回None，让具体的服务层来注册实现
            return None

        self.container.register(
            "ISystemStatus", create_system_status,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 命令总线（本地实现）
        def create_local_command_bus():
            try:
                from zinfra.command.command_bus import CommandBus
                return CommandBus()
            except ImportError:
                # 使用share层的实现（如果存在）
                try:
                    from share.interfaces import SyncInMemoryCommandBus
                    return SyncInMemoryCommandBus()
                except ImportError:
                    # 返回None作为默认值
                    return None

        self.container.register(
            "ICommandBus", create_local_command_bus,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 数据访问门面（如果存在）
        try:
            from zinfra.persistence.data_access_facade import DataAccessFacade

            def create_data_access_facade():
                # 注意：这里可能需要使用不同的方式获取依赖
                # 因为Container和ServiceContainer的API可能不同
                return DataAccessFacade()
        except ImportError:
            pass

    def _register_ui_services(self) -> None:
        """Register UI related services."""
        # UI服务通常不需要在这里注册，因为它们通过@st.cache_resource管理

    def _register_enhanced_training_services(self) -> None:
        """Register enhanced training services."""
        # 注册统一训练编排器（如果存在）
        def create_unified_training_orchestrator():
            try:
                from zservices.training.unified_training_orchestrator import (
                    TrainingOrchestrator,
                )
                # 获取配置管理器的方式可能需要调整
                return TrainingOrchestrator()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "unified_training_orchestrator", create_unified_training_orchestrator,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册AI进化框架 - 统一版本（如果存在）
        def create_ai_evolutionary_framework():
            try:
                from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework
                return AIEvolutionaryFramework()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "ai_evolutionary_framework", create_ai_evolutionary_framework,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册进化监控器（如果存在）
        def create_evolution_monitor():
            try:
                from zcore.rules.governance.evolution_monitor import EvolutionMonitor
                return EvolutionMonitor()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "evolution_monitor", create_evolution_monitor,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册分区进化运行器（如果存在）
        def create_zoned_evolution_runner():
            try:
                from zservices.autogen.zoned_evolution_runner import ZonedEvolutionRunner
                # 注意：这里可能需要调整依赖获取方式
                return ZonedEvolutionRunner()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "zoned_evolution_runner", create_zoned_evolution_runner,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册MoE训练引擎（如果存在）
        def create_moe_training_engine():
            try:
                from strategies.moe.moe_training_engine import MoETrainingConfig, MoETrainingEngine

                # 创建默认MoE训练配置
                moe_config = MoETrainingConfig(
                    # 基础训练配置
                    epochs=100,
                    batch_size=256,
                    learning_rate=0.001,
                    validation_split=0.2,
                    early_stopping_patience=10,

                    # MoE特有配置
                    num_experts=8,
                    expert_capacity=32,
                    load_balancing_weight=0.01,
                    router_z_loss_weight=0.001,

                    # 门控网络配置
                    gating_hidden_dims=[128, 64],
                    gating_dropout=0.1,

                    # 专家模型配置
                    expert_hidden_dims=[256, 128, 64],
                    expert_dropout=0.2,

                    # 学习率调整
                    lr_scheduler_type="cosine",
                    lr_warmup_steps=1000,

                    # 损失权重
                    prediction_loss_weight=1.0,
                    auxiliary_loss_weight=0.1,

                    # 正则化
                    weight_decay=0.01,
                    gradient_clip_norm=1.0,

                    # 早停和保存
                    save_best_model=True,
                    model_save_path="models/moe",

                    # 审计配置
                    stage="moe_training",
                    enable_audit=True,
                )

                return MoETrainingEngine(config=moe_config, trader_id="moe_trader")
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "moe_training_engine", create_moe_training_engine,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

    def _register_evolution_visualization_services(self) -> None:
        """Register evolution visualization enhanced services."""
        # 注册进化数据适配器增强版（如果存在）
        def create_evolution_data_adapter_enhanced():
            try:
                from zapi.adapters.evolution_data_adapter_enhanced import (
                    EvolutionDataAdapterEnhanced,
                )
                # 注意：这里可能需要调整依赖获取方式
                return EvolutionDataAdapterEnhanced()
            except ImportError:
                # 如果导入失败，返回None，允许系统降级运行
                return None

        self.container.register(
            "evolution_data_adapter_enhanced", create_evolution_data_adapter_enhanced,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册进化可视化组件增强版（如果存在）
        def create_evolution_visualization_enhanced():
            try:
                from zui.components.evolution_visualization_enhanced import (
                    EvolutionVisualizationEnhanced,
                )
                # 注意：这里可能需要调整依赖获取方式
                return EvolutionVisualizationEnhanced()
            except ImportError:
                # 如果导入失败，返回None，允许系统降级运行
                return None

        self.container.register(
            "evolution_visualization_enhanced", create_evolution_visualization_enhanced,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册进化监控页面增强版（注意：这里不直接注册页面类，而是注册工厂函数）（如果存在）
        def create_evolution_monitoring_page_enhanced():
            try:
                from zui.pages.evolution_monitoring_page import EvolutionMonitoringPage
                # 返回现有的EvolutionMonitoringPage类，它已经集成了增强功能
                return EvolutionMonitoringPage
            except ImportError:
                # 如果导入失败，返回None
                return None

        self.container.register(
            "evolution_monitoring_page_enhanced", create_evolution_monitoring_page_enhanced,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

    def _register_visualization_services(self) -> None:
        """Register visualization services."""
        # 注册可视化服务工厂（如果存在）
        def create_visualization_service_factory():
            try:
                from zservices.visualization.visualization_service_factory import (
                    VisualizationServiceFactory,
                )
                return VisualizationServiceFactory.get_instance()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "visualization_service_factory", create_visualization_service_factory,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册可视化服务（如果存在）
        def create_visualization_service():
            try:
                from zservices.visualization import get_visualization_service
                return get_visualization_service()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "visualization_service", create_visualization_service,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册可视化管理器工厂（如果存在）
        def create_visualization_manager_factory():
            try:
                from zservices.visualization.visualization_manager_factory import (
                    VisualizationManagerFactory,
                )
                return VisualizationManagerFactory.get_instance()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "visualization_manager_factory", create_visualization_manager_factory,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册可视化管理器（如果存在）
        def create_visualization_manager():
            try:
                from zservices.visualization import get_visualization_manager
                return get_visualization_manager()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "visualization_manager", create_visualization_manager,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册可视化服务接口
        self.container.register(
            "IVisualizationService", create_visualization_service,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

    def _register_market_env_services(self) -> None:
        """Register market environment related services."""
        # 注册市场环境判断服务
        def create_market_env_judge_service():
            try:
                from zinfra.di.market_env_factory import get_market_env_factory
                factory = get_market_env_factory()
                return factory.create_market_env_judge()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "IMarketEnvJudge", create_market_env_judge_service,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册市场环境工厂
        def create_market_env_factory():
            try:
                from zinfra.di.market_env_factory import get_market_env_factory
                return get_market_env_factory()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "IMarketEnvJudgeFactory", create_market_env_factory,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )

        # 注册市场状态提供器（如果存在）
        def create_market_state_provider():
            try:
                from zservices.market_env.data_adapters import MarketDatasetAdapter
                return MarketDatasetAdapter()
            except ImportError:
                # 占位符实现，由具体层提供
                return None

        self.container.register(
            "IMarketStateProvider", create_market_state_provider,
            scope=LifecycleScope.SINGLETON, allow_override=True,
        )


def bootstrap_services(container: Container) -> None:
    """Bootstrap all services in the container."""
    bootstrap = ServiceBootstrap(container)
    bootstrap.register_all_services()


def get_bootstrap_instance() -> ServiceBootstrap:
    """Get a bootstrap instance with default container."""
    from zinfra.di.container import Container
    container = Container.get_instance()
    return ServiceBootstrap(container)
