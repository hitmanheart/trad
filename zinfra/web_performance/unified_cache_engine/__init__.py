"""统一缓存引擎模块

整合现有的缓存管理功能，提供统一的缓存管理接口：
- 整合 UnifiedCacheManager 和 UICacheManager
- 提供多级缓存支持（内存、会话、持久化、分布式）
- 支持多种缓存策略（LRU、LFU、FIFO、TTL、自适应）
- 统一的缓存监控和统计
- 智能缓存清理和优化

## 设计目标

1. **统一接口**：为所有缓存操作提供一致的接口
2. **多级缓存**：支持内存、会话、持久化和分布式缓存
3. **智能策略**：根据数据特性自动选择最优缓存策略
4. **性能监控**：提供详细的缓存性能指标和统计
5. **自动优化**：基于使用模式自动优化缓存配置

## 设计原则

- **透明性**：缓存操作对业务代码透明
- **高性能**：最小化缓存操作开销
- **可扩展**：支持自定义缓存策略和存储后端
- **可观察**：提供丰富的监控和调试信息
- **容错性**：缓存故障不影响业务功能

## 核心组件

- `UnifiedCacheEngine`: 统一缓存引擎，整合所有缓存功能
- `CacheStrategyManager`: 缓存策略管理器
- `CacheMonitor`: 缓存监控器
- `CacheOptimizer`: 缓存优化器
"""

from .cache_monitor import CacheMonitor
from .cache_optimizer import CacheOptimizer
from .cache_strategy_manager import CacheStrategyManager
from .unified_cache_engine import UnifiedCacheEngine

__all__ = [
    "CacheMonitor",
    "CacheOptimizer",
    "CacheStrategyManager",
    "UnifiedCacheEngine",
    "get_unified_cache_engine",
]

class _UnifiedCacheEngineHolder:
    engine: UnifiedCacheEngine | None = None


_UNIFIED_CACHE_ENGINE_HOLDER = _UnifiedCacheEngineHolder()


def get_unified_cache_engine() -> UnifiedCacheEngine:
    """获取统一缓存引擎实例（单例模式）"""
    if _UNIFIED_CACHE_ENGINE_HOLDER.engine is None:
        _UNIFIED_CACHE_ENGINE_HOLDER.engine = UnifiedCacheEngine()
    return _UNIFIED_CACHE_ENGINE_HOLDER.engine
