"""迁移工具模块

提供渐进式直接重构过程中的自动化迁移工具，帮助检测、转换和验证代码变更。

主要功能：
1. 代码分析和依赖检测
2. 导入语句自动更新
3. 方法调用转换
4. 接口兼容性检查
5. 迁移进度跟踪
6. 回滚支持

工具组件：
- CodeAnalyzer: 代码分析器，检测需要迁移的代码
- ImportUpdater: 导入语句更新器
- CallConverter: 方法调用转换器
- CompatibilityChecker: 兼容性检查器
- MigrationTracker: 迁移进度跟踪器
- RollbackManager: 回滚管理器

使用示例：
```python
from tools.migration import MigrationManager

# 创建迁移管理器
migration_manager = MigrationManager()

# 分析代码库
analysis_result = migration_manager.analyze_codebase()

# 执行迁移
migration_result = migration_manager.execute_migration(
    target_files=analysis_result.files_to_migrate,
    dry_run=True  # 先进行试运行
)

# 验证迁移结果
validation_result = migration_manager.validate_migration()

# 如果验证通过，应用迁移
if validation_result.is_valid:
    migration_manager.apply_migration()
```

迁移策略：
1. 渐进式迁移：分批次迁移，降低风险
2. 向后兼容：保持旧接口可用，逐步废弃
3. 自动化验证：每步迁移后自动运行测试
4. 回滚机制：支持快速回滚到迁移前状态
5. 进度跟踪：详细记录迁移进度和状态

安全保障：
- 迁移前自动备份
- 语法检查和编译验证
- 测试用例自动执行
- 依赖关系完整性检查
- 配置一致性验证
"""

from .call_converter import CallConverter
from .code_analyzer import CodeAnalyzer
from .compatibility_checker import CompatibilityChecker
from .import_updater import ImportUpdater
from .migration_manager import MigrationManager
from .migration_tracker import MigrationTracker
from .rollback_manager import RollbackManager

__all__ = [
    "CallConverter",
    "CodeAnalyzer",
    "CompatibilityChecker",
    "ImportUpdater",
    "MigrationManager",
    "MigrationTracker",
    "RollbackManager",
]

# 版本信息
__version__ = "1.0.0"

# 迁移配置
MIGRATION_CONFIG = {
    "batch_size": 10,  # 每批迁移的文件数量
    "backup_enabled": True,  # 是否启用自动备份
    "validation_enabled": True,  # 是否启用迁移验证
    "rollback_enabled": True,  # 是否启用回滚功能
    "progress_tracking": True,  # 是否启用进度跟踪
    "dry_run_first": True,  # 是否先进行试运行
    "test_after_migration": True,  # 迁移后是否运行测试
    "backup_retention_days": 30,  # 备份保留天数
}

# 支持的迁移类型
MIGRATION_TYPES = {
    "IMPORT_UPDATE": "导入语句更新",
    "METHOD_CALL_CONVERSION": "方法调用转换",
    "INTERFACE_MIGRATION": "接口迁移",
    "CONFIG_MIGRATION": "配置迁移",
    "DEPENDENCY_UPDATE": "依赖更新",
}

# 迁移状态
MIGRATION_STATUS = {
    "PENDING": "待处理",
    "IN_PROGRESS": "进行中",
    "COMPLETED": "已完成",
    "FAILED": "失败",
    "ROLLED_BACK": "已回滚",
}
