"""Mock依赖模块

为缺失的依赖提供Mock实现，确保系统完美融合和稳定运行。
所有Mock实现保持与原始接口的一致性，支持优雅降级。
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

# ============================================================================
# zinfra.logging Mock实现
# ============================================================================

class MockLogger:
    """Mock日志记录器，保持接口一致性"""

    def __init__(self, name: str = "mock_logger"):
        self.name = name
        self.level = "INFO"

    def info(self, message: str, *args, **kwargs):
        """记录信息日志"""
        print(f"[INFO] {self.name}: {message}")

    def warning(self, message: str, *args, **kwargs):
        """记录警告日志"""
        print(f"[WARNING] {self.name}: {message}")

    def error(self, message: str, *args, **kwargs):
        """记录错误日志"""
        print(f"[ERROR] {self.name}: {message}")

    def debug(self, message: str, *args, **kwargs):
        """记录调试日志"""
        print(f"[DEBUG] {self.name}: {message}")


def get_logger(name: str = "mock_logger") -> MockLogger:
    """获取Mock日志记录器实例"""
    return MockLogger(name)


# ============================================================================
# zinfra.base.audit Mock实现
# ============================================================================

def generate_trace_id() -> str:
    """生成追踪ID"""
    import uuid
    return str(uuid.uuid4())[:8]


class MockAuditLogger:
    """Mock审计日志记录器"""

    def __init__(self):
        self.logs = []

    def log(self, action: str, details: dict[str, Any] | None = None, trace_id: str | None = None):
        """记录审计日志"""
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "action": action,
            "details": details or {},
            "trace_id": trace_id or generate_trace_id()
        }
        self.logs.append(log_entry)
        print(f"[AUDIT] {action}: {details}")


audit_logger = MockAuditLogger()


# ============================================================================
# zinfra.di Mock实现
# ============================================================================

class MockContainer:
    """Mock依赖注入容器"""

    def __init__(self):
        self._services = {}

    def get(self, service_type: type, default=None):
        """获取服务实例"""
        service_name = (
            service_type.__name__
            if hasattr(service_type, '__name__')
            else str(service_type)
        )
        if service_name not in self._services:
            # 创建Mock实例
            self._services[service_name] = type(f"Mock{service_name}", (), {
                "get_status": lambda: "mock_active",
                "initialize": lambda: None,
                "cleanup": lambda: None
            })()
        return self._services[service_name]

    def register(self, service_type: type, instance: Any):
        """注册服务实例"""
        service_name = (
            service_type.__name__
            if hasattr(service_type, '__name__')
            else str(service_type)
        )
        self._services[service_name] = instance


def get_container() -> MockContainer:
    """获取Mock容器实例"""
    return MockContainer()


# ============================================================================
# zinfra.di.service_locator Mock实现
# ============================================================================

class MockServiceLocator:
    """Mock服务定位器"""

    def __init__(self):
        self.container = get_container()

    def get_service(self, service_type: type):
        """获取服务"""
        return self.container.get(service_type)


ServiceLocator = MockServiceLocator()


# ============================================================================
# zinfra.base.factory_base Mock实现
# ============================================================================

class SingletonFactory:
    """Mock单例工厂基类"""

    _instances = {}

    def __new__(cls, *args, **kwargs):
        if cls not in cls._instances:
            cls._instances[cls] = super().__new__(cls)
        return cls._instances[cls]

    def __init__(self, *args, **kwargs):
        if not hasattr(self, '_initialized'):
            self._initialized = True
            self.initialize(*args, **kwargs)

    def initialize(self, *args, **kwargs):
        """初始化方法，子类可重写"""
        pass


# ============================================================================
# zinfra.utils.error_handler Mock实现
# ============================================================================

def error_handler(func):
    """Mock错误处理装饰器"""
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            print(f"[ERROR_HANDLER] {func.__name__}: {str(e)}")
            return None
    return wrapper


# ============================================================================
# zinfra.config.unified_config_manager_v2 Mock实现
# ============================================================================

class UnifiedConfigManagerV2:
    """Mock统一配置管理器V2"""

    def __init__(self):
        self._config = {
            "system": {
                "debug": True,
                "log_level": "INFO"
            },
            "ui": {
                "theme": "light",
                "refresh_interval": 30
            }
        }

    def get(self, key: str, default=None):
        """获取配置值"""
        keys = key.split('.')
        value = self._config
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        return value

    def set(self, key: str, value: Any):
        """设置配置值"""
        keys = key.split('.')
        config = self._config
        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]
        config[keys[-1]] = value


# ============================================================================
# zinfra.persistence.catalog_service Mock实现
# ============================================================================

@dataclass
class MockCatalogItem:
    """Mock目录项"""
    id: str
    name: str
    type: str
    status: str = "active"
    metadata: dict[str, Any] | None = None


class CatalogService:
    """Mock目录服务"""

    def __init__(self):
        self._items = []

    def get_items(self, item_type: str | None = None) -> list[MockCatalogItem]:
        """获取目录项"""
        if item_type:
            return [item for item in self._items if item.type == item_type]
        return self._items

    def add_item(self, item: MockCatalogItem):
        """添加目录项"""
        self._items.append(item)

    def get_item(self, item_id: str) -> MockCatalogItem | None:
        """获取单个目录项"""
        for item in self._items:
            if item.id == item_id:
                return item
        return None


# ============================================================================
# zinfra.web_performance.contracts Mock实现
# ============================================================================

class RefreshTrigger:
    """Mock刷新触发器"""

    MANUAL = "manual"
    AUTO = "auto"
    SCHEDULED = "scheduled"


class MockRefreshManager:
    """Mock刷新管理器接口实现"""

    def __init__(self):
        self.status = "active"
        self.refresh_count = 0

    def refresh(self, trigger: str = RefreshTrigger.MANUAL):
        """执行刷新"""
        self.refresh_count += 1
        return {"status": "refreshed", "trigger": trigger, "count": self.refresh_count}

    def get_status(self):
        """获取状态"""
        return self.status

    def set_refresh_interval(self, interval: int):
        """设置刷新间隔"""
        pass


# ============================================================================
# zinfra.web_performance.optimization_engine Mock实现
# ============================================================================

class MockUnifiedOptimizationEngine:
    """Mock统一优化引擎"""

    def __init__(self):
        self.optimizations = []

    def optimize(self, target: str, params: dict[str, Any] | None = None):
        """执行优化"""
        optimization = {
            "target": target,
            "params": params or {},
            "timestamp": datetime.now().isoformat(),
            "result": "optimized"
        }
        self.optimizations.append(optimization)
        return optimization

    def get_optimization_history(self):
        """获取优化历史"""
        return self.optimizations


def get_unified_optimization_engine() -> MockUnifiedOptimizationEngine:
    """获取Mock统一优化引擎实例"""
    return MockUnifiedOptimizationEngine()


# ============================================================================
# config.unified_config_v2 Mock实现
# ============================================================================

class MockUnifiedConfig:
    """Mock统一配置"""

    def __init__(self):
        self._config = {
            "database": {
                "host": "localhost",
                "port": 27017
            },
            "redis": {
                "host": "localhost",
                "port": 6379
            },
            "system": {
                "debug": True
            }
        }

    def get(self, key: str, default=None):
        """获取配置"""
        keys = key.split('.')
        value = self._config
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        return value


_unified_config_manager = MockUnifiedConfig()


def get_unified_config():
    """获取统一配置实例"""
    return _unified_config_manager


# ============================================================================
# 导出所有Mock实现
# ============================================================================

__all__ = [
    # Logging
    "MockLogger", "get_logger",
    # Audit
    "generate_trace_id", "audit_logger",
    # DI
    "get_container", "ServiceLocator",
    # Factory
    "SingletonFactory",
    # Error Handler
    "error_handler",
    # Config
    "UnifiedConfigManagerV2", "get_unified_config", "_unified_config_manager",
    # Catalog
    "CatalogService", "MockCatalogItem",
    # Web Performance
    "RefreshTrigger", "MockRefreshManager", "get_unified_optimization_engine",
]
