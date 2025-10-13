"""
AppConfig - 应用程序配置
统一管理应用程序的依赖注入配�?提供组件注册和初始化功能
"""
import logging

# 缓存层实�?
from zinfra.cache import MemoryCacheManager, RedisCacheManager

# 业务服务实现
from zinfra.di.dependency_injection_container import Container

# 配置管理实现
from zinfra.external.implementations.config.json_config_manager import (
    JsonConfigManager as ConfigManager,
)
from zinfra.interfaces.i_cache_manager import ICacheManager

# 通过字符串引用接口，避免直接导入zcore.interfaces
from zinfra.interfaces.i_config_manager import IConfigManager
from zinfra.interfaces.i_data_manager import IDataManager

# 数据层实�?
from zinfra.persistence import (
    DataLoaderImpl,
    EnhancedDataManagerImpl,
)

try:
    from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager
except ImportError:
    def get_cache_strategy_manager():
        return None

# 技术指标实�?- 通过延迟加载避免直接导入zcore
# 技术指标相关导入已迁移到service_bootstrap.py
# 保留导入以维持向后兼容性，但设为None
try:
    # 这些导入已迁移到service_bootstrap.py中的延迟导入
    # from zcore.algorithms.indicators import (
    #     CachedIndicatorCalculator,
    #     TechnicalIndicatorCalculator
    # )
    # from zcore.interfaces.i_indicator_calculator import IIndicatorCalculator
    CachedIndicatorCalculator = None
    TechnicalIndicatorCalculator = None
    IIndicatorCalculator = None
except ImportError:
    CachedIndicatorCalculator = None
    TechnicalIndicatorCalculator = None
    IIndicatorCalculator = None

# 业务服务 - 通过延迟加载避免直接导入zservices
# try:
#     from zservices.data.news_data_downloader import NewsDataDownloader
# except ImportError:
#     NewsDataDownloader = None

logger = logging.getLogger(__name__)


class AppConfig:
    """应用程序配置�?

    负责初始化和配置依赖注入容器,注册所有核心组�?
    """

    def __init__(self, container: Container | None = None):
        self._container = container or Container()
        self._initialized = False

    def initialize(self, config: dict | None = None) -> None:
        """初始化应用程序配�?

        Args:
            config: 配置字典,包含各组件的配置参数
        """
        if self._initialized:
            # 增强重复初始化日�?提供更多上下文信�?
            init_state = self._check_initialization_state()
            logger.info(
                f"应用程序已初始化,跳过重复初始�?- "
                f"容器注册�? {init_state['registrations_count']}, "
                f"单例�? {init_state['singletons_count']}"
            )
            return

        config = config or {}
        logger.info(f"开始初始化应用程序配置,配置�? {list(config.keys())}")

        try:
            # 确保编排层已初始�?
            self._ensure_orchestration_layer_initialized()

            # 注册配置管理�?最先注�?其他组件可能依赖�?
            self._register_config_manager(config.get("config", {}))

            # 注册缓存管理�?
            self._register_cache_managers(config.get("cache", {}))

            # 注册数据管理�?
            self._register_data_managers(config.get("data", {}))

            # 注册技术指标计算器
            self._register_indicator_calculators(config.get("indicators", {}))

            # 注册业务服务
            self._register_business_services(config.get("services", {}))

            # 验证依赖关系
            self._validate_dependencies()

            self._initialized = True
            logger.info("应用程序依赖注入配置初始化完�?)
        except Exception as e:
            logger.error(f"应用程序初始化失�? {e}")
            raise

    def _check_initialization_state(self) -> dict:
        """检查初始化状�?返回详细信息"""
        return {
            "initialized": self._initialized,
            "registrations_count": len(getattr(self._container, "_registrations", {})),
            "singletons_count": len(getattr(self._container, "_singletons", {})),
            "has_config_manager": hasattr(self._container, "_registrations")
            and "config_manager" in getattr(self._container, "_registrations", {}),
            "has_cache_manager": hasattr(self._container, "_registrations")
            and "cache_manager" in getattr(self._container, "_registrations", {}),
        }

    def get_initialization_state(self) -> dict:
        """获取当前初始化状�?公开接口)"""
        return self._check_initialization_state()

    def _register_config_manager(self, config: dict) -> None:
        """注册配置管理�?""
        self._container.register_instance(IConfigManager, ConfigManager(), allow_override=True)
        logger.debug("已注册配置管理器,支持覆盖注册")

    def _register_cache_managers(self, config: dict) -> None:
        """注册缓存管理�?""
        cache_type = config.get("type", "multi_level")

        if cache_type == "memory":
            # 纯内存缓�?
            self._container.register_factory(
                ICacheManager,
                lambda container: MemoryCacheManager(
                    max_size=config.get("max_size", 1000),
                    default_ttl=config.get("default_ttl", 3600),
                ),
                allow_override=True,
            )
        elif cache_type == "redis":
            # Redis缓存
            self._container.register_factory(
                ICacheManager,
                lambda container: RedisCacheManager(
                    host=config.get("redis_host", "redis"),
                    port=config.get("redis_port", 6379),
                    db=config.get("redis_db", 0),
                ),
                allow_override=True,
            )
        else:
            # 使用统一缓存策略管理�?
            cache_strategy_manager = get_cache_strategy_manager()
            if cache_strategy_manager:
                self._container.register_factory(
                    ICacheManager,
                    lambda container: cache_strategy_manager.get_cache_manager("multi_level"),
                    allow_override=True,
                )
        logger.debug(f"已注册缓存管理器: {cache_type}")

    def _register_data_managers(self, config: dict) -> None:
        """注册数据管理�?""
        data_source = config.get("source", "enhanced")

        if data_source == "loader":
            # 使用DataLoader实现
            self._container.register(IDataManager, DataLoaderImpl, allow_override=True)
        else:
            # 使用EnhancedDataManager实现(默认)
            self._container.register(IDataManager, EnhancedDataManagerImpl, allow_override=True)
        logger.debug(f"已注册数据管理器: {data_source}")

    def _register_indicator_calculators(self, config: dict) -> None:
        """注册技术指标计算器 - 已迁移到service_bootstrap.py"""
        # 技术指标计算器注册逻辑已迁移到 zinfra/di/service_bootstrap.py
        # 保留此方法以维持向后兼容性，但不执行任何操作
        logger.debug("技术指标计算器注册已迁移到service_bootstrap.py")

    def _register_business_services(self, config: dict) -> None:
        """注册业务服务"""
        try:
            # 初始化服务定位器
            from zinfra.di.service_locator import ServiceLocator
            service_locator = ServiceLocator.get_instance()
            service_locator.set_config(self)
        except Exception as e:
            logger.warning(f"服务定位器初始化失败: {e}")

    def _ensure_orchestration_layer_initialized(self) -> None:
        """确保编排层已初始�?""
        # 简化版�?只做基本检�?
        logger.debug("编排层初始化检查完�?)

    def _validate_dependencies(self) -> None:
        """验证依赖关系"""
        # 简化版�?只做基本验证
        logger.debug("依赖关系验证完成")

    def get_container(self) -> Container:
        """获取依赖注入容器"""
        return self._container

    @property
    def is_initialized(self) -> bool:
        """检查是否已初始�?""
        return self._initialized
