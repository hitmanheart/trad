"""导入回退工具模块

提供统一的条件导入处理机制，确保系统在依赖缺失时能够优雅降级。
支持自动Mock实现和错误恢复。
"""

import importlib
from functools import wraps
from typing import Any

# 明确导入所需的名称，替代星号导入
from .mock_dependencies import (
    CatalogService,
    RefreshTrigger,
    ServiceLocator,
    SingletonFactory,
    UnifiedConfigManagerV2,
    _unified_config_manager,
    audit_logger,
    error_handler,
    generate_trace_id,
    get_container,
    get_logger,
    get_unified_config,
    get_unified_optimization_engine,
)


class ImportFallback:
    """导入回退管理器"""

    def __init__(self):
        self._fallback_registry: dict[str, Any] = {}
        self._import_cache: dict[str, Any] = {}
        self._failed_imports: set = set()

    def register_fallback(self, module_path: str, fallback_impl: Any):
        """注册回退实现"""
        self._fallback_registry[module_path] = fallback_impl

    def safe_import(
        self, module_path: str, fallback: Any = None, from_list: list | None = None
    ) -> Any:
        """安全导入，支持回退"""
        # 检查缓存
        cache_key = f"{module_path}:{from_list}"
        if cache_key in self._import_cache:
            return self._import_cache[cache_key]

        # 检查是否已知失败
        if module_path in self._failed_imports:
            result = self._get_fallback(module_path, fallback)
            self._import_cache[cache_key] = result
            return result

        try:
            # 尝试导入
            if from_list:
                module = importlib.import_module(module_path)
                if len(from_list) == 1:
                    result = getattr(module, from_list[0])
                else:
                    result = {name: getattr(module, name) for name in from_list}
            else:
                result = importlib.import_module(module_path)

            # 缓存成功结果
            self._import_cache[cache_key] = result
            return result

        except ImportError:
            # 记录失败并使用回退
            self._failed_imports.add(module_path)
            result = self._get_fallback(module_path, fallback)
            self._import_cache[cache_key] = result
            print(f"[IMPORT_FALLBACK] {module_path} -> using fallback: {type(result).__name__}")
            return result

    def _get_fallback(self, module_path: str, fallback: Any = None) -> Any:
        """获取回退实现"""
        if fallback is not None:
            return fallback

        if module_path in self._fallback_registry:
            return self._fallback_registry[module_path]

        # 使用预定义的Mock实现
        fallback_map = {
            "zinfra.logging": get_logger,
            "zinfra.base.audit": type(
                "MockAudit",
                (),
                {"audit_logger": audit_logger, "generate_trace_id": generate_trace_id},
            ),
            "zinfra.di": type("MockDI", (), {"get_container": get_container}),
            "zinfra.di.service_locator": type(
                "MockServiceLocator", (), {"ServiceLocator": ServiceLocator}
            ),
            "zinfra.base.factory_base": type(
                "MockFactory", (), {"SingletonFactory": SingletonFactory}
            ),
            "zinfra.utils.error_handler": type(
                "MockErrorHandler", (), {"error_handler": error_handler}
            ),
            "zinfra.config.unified_config_manager_v2": type(
                "MockConfig", (), {"UnifiedConfigManagerV2": UnifiedConfigManagerV2}
            ),
            "zinfra.persistence.catalog_service": type(
                "MockCatalog", (), {"CatalogService": CatalogService}
            ),
            "zinfra.web_performance.contracts.i_refresh_manager": type(
                "MockContracts", (), {"RefreshTrigger": RefreshTrigger}
            ),
            "zinfra.web_performance.optimization_engine": type(
                "MockOptimization",
                (),
                {"get_unified_optimization_engine": get_unified_optimization_engine},
            ),
            "zinfra.web_performance.optimization_engine.unified_optimization_engine": type(
                "MockOptimizationEngine",
                (),
                {"get_unified_optimization_engine": get_unified_optimization_engine},
            ),
            "config.unified_config_v2": type(
                "MockUnifiedConfigV2",
                (),
                {
                    "get_unified_config": get_unified_config,
                    "_unified_config_manager": _unified_config_manager,
                    "UnifiedConfigManagerV2": UnifiedConfigManagerV2,
                },
            ),
        }

        return fallback_map.get(module_path, type("MockDefault", (), {}))


# 全局导入回退管理器实例
_import_fallback = ImportFallback()


def safe_import(module_path: str, fallback: Any = None, from_list: list | None = None) -> Any:
    """安全导入函数"""
    return _import_fallback.safe_import(module_path, fallback, from_list)


def import_with_fallback(module_path: str, from_list: list | None = None):
    """导入装饰器，支持回退"""

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # 在函数执行前确保导入成功
            _ = safe_import(module_path, from_list=from_list)  # 使用下划线变量表示我们不使用这个值
            return func(*args, **kwargs)

        return wrapper

    return decorator


# ============================================================================
# 预配置常用导入回退
# ============================================================================


def setup_common_fallbacks():
    """设置常用的导入回退"""

    # zinfra模块回退
    _import_fallback.register_fallback("zinfra.logging", get_logger)
    _import_fallback.register_fallback("zinfra.base.audit", audit_logger)
    _import_fallback.register_fallback("zinfra.di", get_container)

    # config模块回退
    _import_fallback.register_fallback("config.unified_config_v2", get_unified_config)

    # zservices模块回退 - 创建通用Mock服务
    class MockService:
        def __init__(self, name: str = "mock_service"):
            self.name = name
            self.status = "active"

        def get_status(self):
            return self.status

        def start(self):
            self.status = "running"

        def stop(self):
            self.status = "stopped"

        def __getattr__(self, name):
            # 动态创建方法
            return lambda *args, **kwargs: f"mock_{name}_result"

    # 注册zservices相关回退
    zservices_modules = [
        "zservices.data.gap_analysis_service",
        "zservices.system.system_status",
        "zservices.utils.data_status_checker",
        "zservices.data.data_download_adapter",
        "zservices.data.unified_data_downloader",
        "zservices.system.background_service_manager",
        "zservices.data.unified_data_status_service",
        "zservices.backtest.engine.backtest_engine",
        "zservices.market_env.model_management",
        "zservices.data.data_type_specific_handler",
    ]

    for module in zservices_modules:
        service_name = module.split(".")[-1]
        _import_fallback.register_fallback(module, MockService(service_name))


# 初始化常用回退
setup_common_fallbacks()


__all__ = ["ImportFallback", "safe_import", "import_with_fallback", "setup_common_fallbacks"]
