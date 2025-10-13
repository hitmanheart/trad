"""优化引擎模块

统一的性能优化引擎，整合所有优化功能。
## 设计目标

1. **统一优化接口**: 提供一致的优化API，简化使用
2. **多层次优化**: 支持UI、数据、内存、CPU、网络、数据库等多个层面的优化
3. **智能优化策略**: 基于性能分析自动选择最佳优化策略
4. **性能监控集成**: 与性能监控系统深度集成，实时优化
5. **可配置优化**: 支持不同优化级别和自定义优化参数

## 设计原则

1. **统一接口**: 所有优化操作通过统一的接口访问
2. **智能决策**: 基于性能数据自动决策优化策略
3. **渐进优化**: 支持从保守到激进的多级优化
4. **可观察**: 提供详细的优化过程监控和报告
5. **安全性**: 确保优化过程不影响系统稳定性

## 核心组件

- `UnifiedOptimizationEngine`: 统一优化引擎，主要入口点
- `OptimizationStrategyManager`: 优化策略管理器
- `PerformanceAnalyzer`: 性能分析器
- `OptimizationScheduler`: 优化调度器

## 使用示例

```python
from zinfra.web_performance.optimization_engine import get_unified_optimization_engine
from zinfra.web_performance.contracts.i_optimizer import OptimizationType

# 获取优化引擎
engine = get_unified_optimization_engine()
engine.initialize()

# 执行单次优化
result = engine.optimize(OptimizationType.UI_RENDERING)

# 开始优化会话
session_id = engine.start_optimization_session([
    OptimizationType.UI_RENDERING,
    OptimizationType.DATA_LOADING
])

# 获取优化建议
recommendations = engine.get_optimization_recommendations()

# 自适应优化
adaptive_session = engine.schedule_adaptive_optimization()
```
"""

from .optimization_scheduler import (
    OptimizationScheduler,
    OptimizationTask,
    ScheduleMode,
    TaskPriority,
    TaskStatus,
    get_optimization_scheduler,
)
from .optimization_strategy_manager import (
    OptimizationConfig,
    OptimizationLevel,
    OptimizationResult,
    OptimizationStrategyManager,
    OptimizationType,
    PerformanceMetrics,
)
from .performance_analyzer import (
    AnalysisResult,
    IssueSeverity,
    PerformanceAnalyzer,
    PerformanceIssue,
    get_performance_analyzer,
)
from .unified_optimization_engine import (
    OptimizationReport,
    OptimizationSession,
    UnifiedOptimizationEngine,
    get_unified_optimization_engine,
)

__all__ = [
    # 主要组件
    "UnifiedOptimizationEngine",
    "get_unified_optimization_engine",
    "OptimizationStrategyManager",
    "PerformanceAnalyzer",
    "get_performance_analyzer",
    "OptimizationScheduler",
    "get_optimization_scheduler",

    # 数据类和枚举
    "OptimizationSession",
    "OptimizationReport",
    "OptimizationLevel",
    "OptimizationType",
    "OptimizationConfig",
    "OptimizationResult",
    "PerformanceMetrics",
    "PerformanceIssue",
    "IssueSeverity",
    "AnalysisResult",
    "OptimizationTask",
    "TaskStatus",
    "TaskPriority",
    "ScheduleMode",
]
