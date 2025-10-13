"""应用程序启动引导模块

提供应用程序启动和初始化的统一入口, 演示依赖注入架构的使�?
"""

import logging
from datetime import datetime
from typing import Any, Optional

from zcore.interfaces import ICacheManager, IConfigManager, IDataManager, IIndicatorCalculator
from zinfra.app_config import get_app_config, get_service, initialize_app

logger = logging.getLogger(__name__)


class ApplicationBootstrap:
    """应用程序启动引导�?
    负责应用程序的启动、配置加载和服务初始�?
    """

    _instance: Optional["ApplicationBootstrap"] = None

    def __init__(self):
        self._initialized = False
        self._config: dict[str, Any] | None = None
        self.is_running = False
        self.start_time: datetime | None = None
        self.config: dict[str, Any] | None = None

    def start(
        self, config_path: str | None = None, config_dict: dict[str, Any] | None = None
    ) -> None:
        """启动应用程序

        Args:
            config_path: 配置文件路径
            config_dict: 配置字典（优先级高于配置文件�?        """
        try:
            # 加载配置
            self._load_config(config_path, config_dict)

            # 初始化依赖注�?            initialize_app(self._config)

            # 验证核心服务
            self._validate_services()

            # 执行启动后初始化
            self._post_initialization()

            self._initialized = True
            self.is_running = True
            self.start_time = datetime.now()
            logger.info("应用程序启动完成")

        except Exception as e:
            logger.error(f"应用程序启动失败: {e}")
            raise

    def startup(self) -> bool:
        """启动应用程序（测试兼容方法）

        Returns:
            启动是否成功
        """
        try:
            # 加载配置
            self._load_configuration()

            # 初始化服�?            self._initialize_services()

            # 验证服务
            if not self._validate_services():
                return False

            # 启动后初始化
            self._post_startup_initialization()

            self._initialized = True
            self.is_running = True
            self.start_time = datetime.now()
            logger.info("应用程序启动完成")
            return True

        except Exception as e:
            logger.error(f"应用程序启动失败: {e}")
            return False

    def _get_default_config(self) -> dict:
        """获取默认配置"""
        return {
            "database": {"host": "localhost", "port": 27017, "name": "trading_db"},
            "cache": {"host": "localhost", "port": 6379},
        }

    def _load_configuration(self) -> None:
        """加载配置"""
        try:
            # 初始化应用配�?            self.config = initialize_app()
            logger.info("配置加载完成")
        except Exception as e:
            logger.error(f"配置加载失败: {e}")
            raise

    def _initialize_services(self) -> None:
        """初始化服务（测试兼容方法�?""
        try:
            # 获取应用配置和容�?            app_config = get_app_config()
            if app_config and hasattr(app_config, "get_container"):
                container = app_config.get_container()
                if container:
                    # 解析核心服务以确保它们被正确初始�?                    # 初始化服务字�?                    self._services = {}

                    services_to_init = [
                        (IConfigManager, "config_manager"),
                        (ICacheManager, "cache_manager"),
                        (IDataManager, "data_manager"),
                        (IIndicatorCalculator, "indicator_calculator"),
                    ]

                    for service_type, service_name in services_to_init:
                        service = container.resolve(service_type)
                        self._services[service_name] = service
                        logger.debug(f"服务 {service_type.__name__} 初始化完�?)
                else:
                    logger.warning("容器不可�?)
            else:
                logger.warning("无法获取应用配置或容�?)

        except Exception as e:
            logger.error(f"服务初始化失�? {e}")
            raise

    def _post_startup_initialization(self) -> None:
        """启动后初始化（测试兼容方法）"""
        self._post_initialization()

    def _load_config(self, config_path: str | None, config_dict: dict[str, Any] | None) -> None:
        """加载配置"""
        if config_dict:
            self._config = config_dict
            logger.info("使用提供的配置字�?)
        elif config_path:
            # 从文件加载配�?            import json

            try:
                with open(config_path, encoding="utf-8") as f:
                    self._config = json.load(f)
                logger.info(f"从文件加载配�? {config_path}")
            except Exception as e:
                logger.warning(f"加载配置文件失败: {e}, 使用默认配置")
                self._config = self._get_default_config()
        else:
            self._config = self._get_default_config()
            logger.info("使用默认配置")

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "cache": {
                "type": "multi_level",
                "memory": {"max_size": 1000, "default_ttl": 3600},
                "redis": {"host": "redis", "port": 6379, "db": 0},
            },
            "data": {"source": "enhanced"},
            "indicators": {"use_cache": True},
        }

    def _validate_services(self) -> bool:
        """验证服务状�?
        Returns:
            bool: 所有服务都健康时返回True, 否则返回False
        """
        try:
            app_config = get_app_config()
            if not app_config or not hasattr(app_config, "get_container"):
                logger.error("应用配置或容器不可用")
                return False

            container = app_config.get_container()
            if not container:
                logger.error("依赖注入容器不可�?)
                return False

            # 验证核心服务
            services_to_validate = [IDataManager, ICacheManager]

            for service_type in services_to_validate:
                try:
                    service = container.resolve(service_type)
                    if hasattr(service, "health_check"):
                        health_result = service.health_check()
                        # 检查健康状�? 支持多种格式: HealthStatus对象�?                        # {'healthy': True} �?{'status': 'healthy'}
                        if hasattr(health_result, "healthy"):
                            # HealthStatus对象
                            is_healthy = health_result.healthy
                            error_msg = (
                                health_result.message
                                if hasattr(health_result, "message")
                                else "未知错误"
                            )
                        elif isinstance(health_result, dict):
                            # 字典格式
                            is_healthy = (
                                health_result.get("healthy", False)
                                or health_result.get("status") == "healthy"
                            )
                            error_msg = health_result.get("message") or health_result.get(
                                "error", "未知错误"
                            )
                        else:
                            # 布尔值或其他格式
                            is_healthy = bool(health_result)
                            error_msg = "健康检查返回非预期格式"

                        if not is_healthy:
                            logger.error(f"服务 {service_type.__name__} 健康检查失�? {error_msg}")
                            return False
                except Exception as e:
                    logger.error(f"服务 {service_type.__name__} 验证失败: {e}")
                    return False

            return True
        except Exception as e:
            logger.error(f"服务验证失败: {e}")
            return False

    def _post_initialization(self) -> None:
        """启动后初始化"""
        try:
            # 预热缓存
            cache_manager = get_service(ICacheManager)
            if hasattr(cache_manager, "warm_up"):
                cache_manager.warm_up()
                logger.debug("缓存预热完成")

            # 初始化数据连�?            data_manager = get_service(IDataManager)
            if hasattr(data_manager, "initialize"):
                data_manager.initialize()
                logger.debug("数据管理器初始化完成")

        except Exception as e:
            logger.warning(f"启动后初始化部分失败: {e}")

    def is_initialized(self) -> bool:
        """检查是否已初始�?""
        return self._initialized

    def get_config(self) -> dict[str, Any] | None:
        """获取当前配置"""
        return self._config

    def get_status(self) -> dict[str, Any]:
        """获取应用程序状�?
        Returns:
            包含运行状态、启动时间和运行时长的字�?        """
        status = {"running": self.is_running, "start_time": self.start_time, "uptime": None}

        if self.is_running and self.start_time:
            uptime_seconds = (datetime.now() - self.start_time).total_seconds()
            status["uptime"] = uptime_seconds

        return status

    def _cleanup_resources(self) -> None:
        """清理�?""
        try:
            # 清理缓存
            cache_manager = self._services.get("cache_manager")
            if cache_manager and hasattr(cache_manager, "clear"):
                cache_manager.clear()
            logger.info("资清理完�?)
        except Exception as e:
            logger.error(f"资清理失�? {e}")
            raise

    def shutdown(self) -> None:
        """关闭应用程序"""
        if not self._initialized:
            return

        try:
            logger.info("开始关闭应用程�?..")

            # 清理�?            try:
                self._cleanup_resources()
            except Exception as cleanup_error:
                logger.error(f"资清理时发生错误: {cleanup_error}")

            # 重置状�?            self._initialized = False
            self.is_running = False
            self.start_time = None

            logger.info("应用程序关闭完成")
        except Exception as e:
            logger.error(f"关闭应用程序时发生错�? {e}")
            # 即使出现异常, 也要确保状态被重置
            self.is_running = False
            self.start_time = None


# 全局启动引导实例（现在使用类属性）


def get_bootstrap() -> ApplicationBootstrap:
    """获取全局启动引导实例

    Returns:
        全局启动引导实例
    """
    if ApplicationBootstrap._instance is None:
        ApplicationBootstrap._instance = ApplicationBootstrap()
    return ApplicationBootstrap._instance


def start_application(
    config_path: str | None = None, config_dict: dict[str, Any] | None = None
) -> bool:
    """启动应用程序的便捷函�?
    Args:
        config_path: 配置文件路径
        config_dict: 配置字典

    Returns:
        启动是否成功
    """
    bootstrap = get_bootstrap()
    return bootstrap.startup()


def shutdown_application() -> None:
    """关闭应用程序的便捷函�?""
    bootstrap = get_bootstrap()
    bootstrap.shutdown()


def is_application_running() -> bool:
    """检查应用程序是否正在运�?
    Returns:
        是否正在运行
    """
    bootstrap = get_bootstrap()
    return bootstrap.is_initialized()


def get_application_status() -> dict[str, Any]:
    """获取应用程序状态的便捷函数

    Returns:
        应用程序状态字�?    """
    bootstrap = get_bootstrap()
    return bootstrap.get_status()


# 使用示例和测试函�?def demo_usage():
    """演示依赖注入架构的使�?""
    print("=== 依赖注入架构使用演示 ===")

    try:
        # 启动应用程序
        print("1. 启动应用程序...")
        start_application()

        # 获取服务实例
        print("2. 获取服务实例...")
        data_manager = get_service(IDataManager)
        cache_manager = get_service(ICacheManager)
        indicator_calculator = get_service(IIndicatorCalculator)

        print(f"   数据管理�? {type(data_manager).__name__}")
        print(f"   缓存管理�? {type(cache_manager).__name__}")
        print(f"   指标计算�? {type(indicator_calculator).__name__}")

        # 测试服务功能
        print("3. 测试服务功能...")

        # 测试缓存
        cache_manager.set("test_key", "test_value")
        cached_value = cache_manager.get("test_key")
        print(f"   缓存测试: {cached_value}")

        # 测试健康检�?        print("4. 执行健康检�?..")
        for service_type, service_name in [
            (ICacheManager, "缓存管理�?),
            (IDataManager, "数据管理�?),
        ]:
            service = get_service(service_type)
            if hasattr(service, "health_check"):
                health = service.health_check()
                print(f"   {service_name}: {health}")

        print("5. 演示完成")

    except Exception as e:
        print(f"演示过程中出�? {e}")
    finally:
        # 关闭应用程序
        print("6. 关闭应用程序...")
        shutdown_application()


if __name__ == "__main__":
    # 配置日志
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )

    # 运行演示
    demo_usage()
