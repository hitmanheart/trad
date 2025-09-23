# 核心数据服务 - 已迁移到 infra.persistence
# 保留向后兼容的导入,但建议直接从新位置导入

# 数据加载器实现
from infra.persistence.data_loader_impl import DataLoaderImpl

# 数据管理器实现
from infra.persistence.enhanced_data_manager_impl import EnhancedDataManagerImpl

# 数据完整性服务
from infra.persistence.data_integrity_service import DataIntegrityService

# 为了兼容测试中的引用方式，创建data_integrity_service模块别名
import infra.persistence.data_integrity_service as data_integrity_service

# 导入IntegrityLevel到data_integrity_service模块中
from infra.int_data.i_data_integrity_service import IntegrityCheckLevel

data_integrity_service.IntegrityLevel = IntegrityCheckLevel

# 编排层全局实例 - 暂时设为None，避免导入错误
try:
    from infra.persistence.orchestration_globals import (
        data_orchestrator,
        data_service_registry,
    )
except ImportError:
    # 如果导入失败，设置为None
    data_orchestrator = None
    data_service_registry = None

# 临时兼容性导入 - 避免导入错误
data_service_coordinator_adapter = None

__all__ = [
    # 数据服务实现
    "DataLoaderImpl",
    "EnhancedDataManagerImpl",
    "DataIntegrityService",
    "data_integrity_service",
    # 编排层组件
    "data_orchestrator",
    "data_service_registry",
    # 兼容性导入
    "data_service_coordinator_adapter",
]
