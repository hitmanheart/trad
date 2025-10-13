# API变更文档 - 渐进式直接重构

## 概述

本文档详细记录了渐进式直接重构过程中所有核心接口的变更，包括before/after对比、迁移示例和兼容性说明。所有变更都遵循向后兼容原则，确保平滑迁移。

## 变更分类

### 1. 接口重构类型
- **接口统一**: 合并重复接口，统一命名规范
- **方法签名优化**: 简化参数，增强类型安全
- **依赖解耦**: 消除循环依赖，重构接口层次
- **性能优化**: 优化接口设计，提升执行效率

### 2. 兼容性策略
- **渐进式迁移**: 新旧接口并存，逐步迁移
- **适配器模式**: 为旧接口提供适配器支持
- **弃用警告**: 标记过时接口，提供迁移指导
- **版本控制**: 接口版本化管理

## 核心接口变更

### 1. 数据管理接口 (IDataManager)

#### 1.1 接口位置变更

**Before (当前)**:
```python
# 分散在多个位置
from zinfra.interfaces.i_data_manager import IDataManager
from zcore.interfaces import IDataManager  # 重复定义
from share.interfaces.i_data_manager import IDataManager  # 又一个重复
```

**After (目标)**:
```python
# 统一到share层，零依赖
from share.interfaces.i_data_manager import IDataManager
```

**迁移示例**:
```python
# 旧代码
try:
    from zinfra.interfaces.i_data_manager import IDataManager
except ImportError:
    from zcore.interfaces import IDataManager

# 新代码
from share.interfaces.i_data_manager import IDataManager
```

#### 1.2 方法签名优化

**Before**:
```python
class IDataManager(ABC):
    @abstractmethod
    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs,
    ) -> Any | None:
        """获取股票数据"""
        pass
    
    @abstractmethod
    def get_index_data(
        self,
        symbol: str,
        start_date: str | datetime,
        end_date: str | datetime,
        frequency: str = "daily",
        **kwargs,
    ) -> Any | None:
        """获取指数数据"""
        pass
```

**After**:
```python
from dataclasses import dataclass
from enum import Enum
from typing import Generic, TypeVar

T = TypeVar('T')

class DataFrequency(Enum):
    DAILY = "daily"
    MINUTE_1 = "1min"
    MINUTE_5 = "5min"
    MINUTE_15 = "15min"
    MINUTE_30 = "30min"
    HOUR_1 = "1h"

class AssetType(Enum):
    STOCK = "stock"
    INDEX = "index"
    FUND = "fund"
    BOND = "bond"

@dataclass
class DataRequest:
    """统一数据请求对象"""
    symbol: str
    asset_type: AssetType
    start_date: datetime
    end_date: datetime
    frequency: DataFrequency = DataFrequency.DAILY
    fields: list[str] | None = None
    use_cache: bool = True

class IDataManager(ABC, Generic[T]):
    @abstractmethod
    def get_data(self, request: DataRequest) -> T | None:
        """统一数据获取接口"""
        pass
    
    @abstractmethod
    def get_batch_data(self, requests: list[DataRequest]) -> dict[str, T]:
        """批量数据获取"""
        pass
    
    @abstractmethod
    def validate_data(self, data: T, request: DataRequest) -> bool:
        """数据验证"""
        pass
```

**迁移示例**:
```python
# 旧代码
data_manager = get_data_manager()
stock_data = data_manager.get_stock_data(
    symbol="000001.SZ",
    start_date="2024-01-01",
    end_date="2024-12-31",
    frequency="daily"
)

# 新代码
from share.interfaces.i_data_manager import DataRequest, AssetType, DataFrequency

data_manager = get_data_manager()
request = DataRequest(
    symbol="000001.SZ",
    asset_type=AssetType.STOCK,
    start_date=datetime(2024, 1, 1),
    end_date=datetime(2024, 12, 31),
    frequency=DataFrequency.DAILY
)
stock_data = data_manager.get_data(request)
```

### 2. 缓存管理接口 (ICacheManager)

#### 2.1 接口统一

**Before (分散定义)**:
```python
# zinfra/interfaces/i_cache_manager.py
class ICacheManager(ABC):
    def get(self, key: str) -> Any: pass
    def set(self, key: str, value: Any, ttl: int = None) -> bool: pass

# zinfra/web_performance/contracts/i_cache_manager.py  
class ICacheManager(ABC):
    def get(self, key: str, default: Any = None) -> Any: pass
    def put(self, key: str, value: Any, level: CacheLevel) -> bool: pass

# share/interfaces/i_cache_manager.py
class ICacheManager(ABC):
    def get(self, key: str, default: Any = None) -> Any: pass
    def set(self, key: str, value: Any, ttl: timedelta = None) -> bool: pass
```

**After (统一定义)**:
```python
from share.interfaces.i_cache_manager import (
    ICacheManager,
    CacheLevel,
    CacheStrategy,
    CachePriority,
    CacheStats
)

class ICacheManager(ABC):
    """统一缓存管理接口"""
    
    @abstractmethod
    def get(self, key: str, default: Any = None) -> Any:
        """获取缓存值"""
        pass
    
    @abstractmethod
    def set(
        self, 
        key: str, 
        value: Any, 
        ttl: timedelta | None = None,
        level: CacheLevel = CacheLevel.MEMORY,
        priority: CachePriority = CachePriority.NORMAL
    ) -> bool:
        """设置缓存值"""
        pass
    
    @abstractmethod
    def delete(self, key: str) -> bool:
        """删除缓存"""
        pass
    
    @abstractmethod
    def clear(self, level: CacheLevel | None = None) -> bool:
        """清空缓存"""
        pass
    
    @abstractmethod
    def get_stats(self) -> CacheStats:
        """获取缓存统计"""
        pass
```

**迁移示例**:
```python
# 旧代码 (多种不同的接口)
from zinfra.interfaces.i_cache_manager import ICacheManager
cache_manager = get_cache_manager()
cache_manager.set("key", "value", ttl=3600)  # ttl是秒数

# 新代码 (统一接口)
from share.interfaces.i_cache_manager import ICacheManager, CacheLevel
from datetime import timedelta

cache_manager = get_cache_manager()
cache_manager.set(
    key="key", 
    value="value", 
    ttl=timedelta(hours=1),  # 使用timedelta
    level=CacheLevel.MEMORY
)
```

### 3. 服务注册接口 (IServiceRegistry)

#### 3.1 泛型化改造

**Before**:
```python
class IServiceRegistry(ABC):
    @abstractmethod
    def register_service(self, service_id: str, service: Any) -> bool:
        pass
    
    @abstractmethod
    def get_service(self, service_id: str) -> Any | None:
        pass
    
    @abstractmethod
    def unregister_service(self, service_id: str) -> bool:
        pass
```

**After**:
```python
from typing import Generic, TypeVar
from dataclasses import dataclass
from enum import Enum

T = TypeVar('T')

class ServiceLifecycleState(Enum):
    REGISTERED = "registered"
    INITIALIZING = "initializing"
    ACTIVE = "active"
    INACTIVE = "inactive"
    ERROR = "error"
    UNREGISTERED = "unregistered"

@dataclass
class ServiceRegistration(Generic[T]):
    """服务注册信息"""
    service_id: str
    service_instance: T
    service_type: type[T]
    metadata: dict[str, Any]
    state: ServiceLifecycleState
    registered_at: datetime
    dependencies: list[str] = None

class IServiceRegistry(ABC, Generic[T]):
    """泛型化服务注册表接口"""
    
    @abstractmethod
    def register_service(self, registration: ServiceRegistration[T]) -> bool:
        """注册服务"""
        pass
    
    @abstractmethod
    def get_service(self, service_id: str) -> ServiceRegistration[T] | None:
        """获取服务注册信息"""
        pass
    
    @abstractmethod
    def get_service_instance(self, service_id: str) -> T | None:
        """获取服务实例"""
        pass
    
    @abstractmethod
    def unregister_service(self, service_id: str) -> bool:
        """注销服务"""
        pass
    
    @abstractmethod
    def update_service_state(self, service_id: str, state: ServiceLifecycleState) -> bool:
        """更新服务状态"""
        pass
    
    @abstractmethod
    def get_services_by_type(self, service_type: type[T]) -> list[ServiceRegistration[T]]:
        """按类型获取服务"""
        pass
```

**迁移示例**:
```python
# 旧代码
registry = get_service_registry()
registry.register_service("data_manager", data_manager_instance)
service = registry.get_service("data_manager")

# 新代码
from share.interfaces.i_service_registry import ServiceRegistration, ServiceLifecycleState

registry = get_service_registry()
registration = ServiceRegistration(
    service_id="data_manager",
    service_instance=data_manager_instance,
    service_type=IDataManager,
    metadata={"version": "1.0", "description": "数据管理服务"},
    state=ServiceLifecycleState.ACTIVE,
    registered_at=datetime.now()
)
registry.register_service(registration)
service_instance = registry.get_service_instance("data_manager")
```

### 4. 数据操作服务接口 (IDataOperationService)

#### 4.1 操作类型标准化

**Before**:
```python
class IDataOperationService(ABC):
    @abstractmethod
    def download_data(self, symbol: str, data_type: str) -> bool:
        pass
    
    @abstractmethod
    def update_data(self, symbol: str, data_type: str) -> bool:
        pass
    
    @abstractmethod
    def check_data_status(self, symbol: str, data_type: str) -> dict:
        pass
```

**After**:
```python
from enum import Enum
from dataclasses import dataclass
from typing import Generic, TypeVar

class OperationType(Enum):
    FULL_LOAD = "full_load"
    INCREMENTAL = "incremental"
    UNIFIED_DOWNLOAD = "unified_download"
    STATUS_CHECK = "status_check"
    VALIDATION = "validation"

class OperationStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

@dataclass
class OperationRequest:
    """操作请求对象"""
    operation_id: str
    operation_type: OperationType
    target_symbols: list[str]
    data_types: list[str]
    parameters: dict[str, Any]
    priority: int = 100
    timeout: timedelta | None = None

@dataclass
class OperationResult:
    """操作结果对象"""
    operation_id: str
    status: OperationStatus
    success_count: int
    failure_count: int
    results: dict[str, Any]
    errors: list[str]
    execution_time: timedelta
    completed_at: datetime | None = None

class IDataOperationService(ABC):
    """统一数据操作服务接口"""
    
    @abstractmethod
    def execute_operation(self, request: OperationRequest) -> str:
        """执行数据操作，返回操作ID"""
        pass
    
    @abstractmethod
    def get_operation_status(self, operation_id: str) -> OperationResult | None:
        """获取操作状态"""
        pass
    
    @abstractmethod
    def cancel_operation(self, operation_id: str) -> bool:
        """取消操作"""
        pass
    
    @abstractmethod
    def get_operation_history(
        self, 
        limit: int = 100,
        operation_type: OperationType | None = None
    ) -> list[OperationResult]:
        """获取操作历史"""
        pass
```

**迁移示例**:
```python
# 旧代码
service = get_data_operation_service()
success = service.download_data("000001.SZ", "stock_daily")
status = service.check_data_status("000001.SZ", "stock_daily")

# 新代码
from share.interfaces.i_data_operation_service import (
    OperationRequest, OperationType
)

service = get_data_operation_service()
request = OperationRequest(
    operation_id=f"download_{uuid.uuid4()}",
    operation_type=OperationType.UNIFIED_DOWNLOAD,
    target_symbols=["000001.SZ"],
    data_types=["stock_daily"],
    parameters={"use_cache": True, "validate": True}
)
operation_id = service.execute_operation(request)
result = service.get_operation_status(operation_id)
```

### 5. 配置管理接口 (IConfigManager)

#### 5.1 配置层次化管理

**Before**:
```python
class IConfigManager(ABC):
    @abstractmethod
    def get_config(self, key: str, default: Any = None) -> Any:
        pass
    
    @abstractmethod
    def set_config(self, key: str, value: Any) -> bool:
        pass
```

**After**:
```python
from enum import Enum
from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar('T')

class ConfigScope(Enum):
    GLOBAL = "global"
    MODULE = "module"
    SERVICE = "service"
    USER = "user"
    SESSION = "session"

class ConfigSource(Enum):
    FILE = "file"
    ENVIRONMENT = "environment"
    DATABASE = "database"
    REMOTE = "remote"
    DEFAULT = "default"

@dataclass
class ConfigEntry(Generic[T]):
    """配置条目"""
    key: str
    value: T
    scope: ConfigScope
    source: ConfigSource
    description: str | None = None
    is_sensitive: bool = False
    last_updated: datetime | None = None

class IConfigManager(ABC):
    """层次化配置管理接口"""
    
    @abstractmethod
    def get_config(
        self, 
        key: str, 
        default: T = None,
        scope: ConfigScope = ConfigScope.GLOBAL
    ) -> T:
        """获取配置值"""
        pass
    
    @abstractmethod
    def set_config(
        self, 
        key: str, 
        value: T,
        scope: ConfigScope = ConfigScope.GLOBAL,
        description: str | None = None
    ) -> bool:
        """设置配置值"""
        pass
    
    @abstractmethod
    def get_config_entry(self, key: str, scope: ConfigScope = None) -> ConfigEntry | None:
        """获取配置条目详情"""
        pass
    
    @abstractmethod
    def get_configs_by_scope(self, scope: ConfigScope) -> dict[str, ConfigEntry]:
        """按作用域获取配置"""
        pass
    
    @abstractmethod
    def reload_config(self, source: ConfigSource | None = None) -> bool:
        """重新加载配置"""
        pass
    
    @abstractmethod
    def validate_config(self, key: str, value: Any) -> bool:
        """验证配置值"""
        pass
```

**迁移示例**:
```python
# 旧代码
config_manager = get_config_manager()
db_host = config_manager.get_config("database.host", "localhost")
config_manager.set_config("cache.ttl", 3600)

# 新代码
from share.interfaces.i_config_manager import ConfigScope

config_manager = get_config_manager()
db_host = config_manager.get_config(
    "database.host", 
    default="localhost",
    scope=ConfigScope.GLOBAL
)
config_manager.set_config(
    "cache.ttl", 
    3600,
    scope=ConfigScope.SERVICE,
    description="缓存过期时间(秒)"
)
```

## 高频使用方法变更

### 1. 数据获取方法

#### get_stock_data / get_index_data → get_data

**影响范围**: 300+ 调用点

**Before**:
```python
# 分散的方法
data_manager.get_stock_data(symbol, start_date, end_date)
data_manager.get_index_data(symbol, start_date, end_date)
data_manager.get_fund_data(symbol, start_date, end_date)
```

**After**:
```python
# 统一方法
request = DataRequest(symbol=symbol, asset_type=AssetType.STOCK, ...)
data_manager.get_data(request)
```

### 2. 服务注册方法

#### register_service → register_service (签名变更)

**影响范围**: 150+ 调用点

**Before**:
```python
registry.register_service("service_id", service_instance)
```

**After**:
```python
registration = ServiceRegistration(
    service_id="service_id",
    service_instance=service_instance,
    service_type=type(service_instance),
    metadata={},
    state=ServiceLifecycleState.ACTIVE,
    registered_at=datetime.now()
)
registry.register_service(registration)
```

### 3. 缓存操作方法

#### set/get → set/get (参数变更)

**影响范围**: 200+ 调用点

**Before**:
```python
cache.set("key", value, ttl=3600)  # ttl是秒数
cache.get("key", default_value)
```

**After**:
```python
cache.set("key", value, ttl=timedelta(hours=1), level=CacheLevel.MEMORY)
cache.get("key", default=default_value)
```

## 迁移工具支持

### 1. 自动化迁移脚本

```python
# tools/migration/api_migrator.py
class APIMigrator:
    """API迁移工具"""
    
    def migrate_data_manager_calls(self, file_path: str) -> bool:
        """迁移数据管理器调用"""
        pass
    
    def migrate_cache_manager_calls(self, file_path: str) -> bool:
        """迁移缓存管理器调用"""
        pass
    
    def migrate_service_registry_calls(self, file_path: str) -> bool:
        """迁移服务注册表调用"""
        pass
```

### 2. 兼容性检查工具

```python
# tools/migration/compatibility_checker.py
class CompatibilityChecker:
    """兼容性检查工具"""
    
    def check_interface_compatibility(self, old_interface: type, new_interface: type) -> bool:
        """检查接口兼容性"""
        pass
    
    def generate_migration_report(self, directory: str) -> dict[str, Any]:
        """生成迁移报告"""
        pass
```

## 弃用时间表

### 阶段一 (Week 1-3): 基础设施层
- 发布新接口定义
- 添加弃用警告到旧接口
- 提供适配器支持

### 阶段二 (Week 4-7): 核心服务层
- 迁移核心服务实现
- 更新高频调用点
- 保持向后兼容

### 阶段三 (Week 8-12): 业务服务层
- 迁移业务服务
- 更新业务逻辑调用
- 逐步移除适配器

### 阶段四 (Week 13-15): 清理阶段
- 移除弃用接口
- 清理适配器代码
- 完成文档更新

## 兼容性矩阵

| 接口 | 当前版本 | 目标版本 | 兼容性 | 迁移复杂度 | 影响范围 |
|------|----------|----------|--------|------------|----------|
| IDataManager | 1.0 | 2.0 | 向后兼容 | 中等 | 300+ 文件 |
| ICacheManager | 1.0 | 2.0 | 部分兼容 | 低 | 200+ 文件 |
| IServiceRegistry | 1.0 | 2.0 | 向后兼容 | 高 | 150+ 文件 |
| IDataOperationService | 1.0 | 2.0 | 向后兼容 | 中等 | 100+ 文件 |
| IConfigManager | 1.0 | 2.0 | 向后兼容 | 低 | 80+ 文件 |

## 测试策略

### 1. 接口兼容性测试
```python
def test_interface_compatibility():
    """测试接口向后兼容性"""
    # 测试旧接口调用仍然有效
    # 测试新接口功能正确
    # 测试适配器正确转换
```

### 2. 性能回归测试
```python
def test_performance_regression():
    """测试性能不降级"""
    # 对比新旧接口性能
    # 确保性能提升或至少不降级
```

### 3. 功能完整性测试
```python
def test_functional_completeness():
    """测试功能完整性"""
    # 确保所有原有功能都能正常工作
    # 验证新功能按预期工作
```

## 回滚策略

### 1. 配置开关
```python
# config/migration.yaml
api_migration:
  enable_new_interfaces: true
  fallback_to_old_interfaces: true
  migration_mode: "gradual"  # gradual, immediate, rollback
```

### 2. 适配器保留
- 在整个迁移期间保留适配器
- 提供快速回滚到旧接口的能力
- 监控新接口的稳定性

### 3. 监控告警
- 监控新接口的错误率
- 监控性能指标
- 自动回滚机制

## 文档更新

### 1. API文档
- 更新所有接口的API文档
- 提供迁移示例
- 标记弃用接口

### 2. 开发指南
- 更新开发最佳实践
- 提供新接口使用指南
- 常见问题解答

### 3. 变更日志
- 详细记录所有变更
- 提供版本对比
- 迁移检查清单

通过这个详细的API变更文档，开发团队可以清楚地了解每个接口的变更内容，按照提供的迁移示例进行代码更新，确保整个系统的平滑迁移。