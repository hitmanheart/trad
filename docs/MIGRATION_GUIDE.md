# 配置管理迁移指南

## 概述

本指南帮助开发者从分散的配置管理方式迁移到统一的配置管理接口。新的统一配置管理系统提供了更好的一致性、缓存机制和向后兼容性。

## 迁移前后对比

### 旧的配置访问方式

```python
# 分散的配置文件访问
import json
from pathlib import Path

# 读取主配置
with open('config/config.json') as f:
    config = json.load(f)

# 读取策略配置
with open('config/simple_trader_config.json') as f:
    strategy_config = json.load(f)

# 读取HPO配置
with open('config/hpo_config.json') as f:
    hpo_config = json.load(f)

# 导入Python配置
from config.redis_sizing import get_redis_config
redis_config = get_redis_config('production')
```

### 新的统一配置访问方式

```python
# 统一配置接口
from config.unified_config import (
    get_config,
    get_redis_config,
    get_mongodb_config,
    get_strategy_config,
    get_backtest_config,
    reload_config
)

# 获取任意配置
config = get_config()  # 获取完整配置
data_sources = get_config('data_sources')  # 获取特定节点
tushare_token = get_config('data_sources.tushare.token')  # 嵌套访问

# 获取专门的配置
redis_config = get_redis_config()
mongodb_config = get_mongodb_config()
strategy_config = get_strategy_config()
backtest_config = get_backtest_config()
```

## 详细迁移步骤

### 1. 配置文件整合

配置整合脚本已经将分散的配置文件整合到主配置文件中：

```bash
# 运行配置整合（已完成）
docker compose exec app python config/config_consolidator.py
```

整合后的配置结构：
```json
{
  "data_sources": { ... },
  "strategies": { ... },
  "redis": { ... },
  "mongodb": { ... },
  "strategy_configs": {
    "simple_trader_config": { ... },
    "optimized_trader_config": { ... }
  },
  "hpo_configs": {
    "hpo_config": { ... },
    "adaptive_threshold_hpo": { ... }
  },
  "minute_data": { ... },
  "redis_sizing": { ... }
}
```

### 2. 代码迁移示例

#### 数据源配置访问

```python
# 旧方式
with open('config/config.json') as f:
    config = json.load(f)
tushare_config = config['data_sources']['tushare']

# 新方式
from config.unified_config import get_config
tushare_config = get_config('data_sources.tushare')
```

#### 策略配置访问

```python
# 旧方式
with open('config/simple_trader_config.json') as f:
    strategy_config = json.load(f)

# 新方式
from config.unified_config import get_strategy_config
strategy_config = get_strategy_config('simple_trader_config')
```

#### Redis配置访问

```python
# 旧方式
from config.redis_sizing import get_redis_config
redis_config = get_redis_config('production')

# 新方式
from config.unified_config import get_redis_config
redis_config = get_redis_config()
```

### 3. 向后兼容性

为了确保平滑迁移，统一配置接口提供了向后兼容的函数：

```python
from config.unified_config import (
    get_data_source_priority,  # 兼容旧的数据源优先级访问
    get_tushare_config,        # 兼容旧的Tushare配置访问
    get_cache_config           # 兼容旧的缓存配置访问
)

# 这些函数保持与旧接口相同的行为
priority = get_data_source_priority('stock_daily')
tushare_config = get_tushare_config()
cache_config = get_cache_config()
```

### 4. 错误处理和默认值

新接口提供了更好的错误处理：

```python
# 带默认值的配置访问
value = get_config('nonexistent.key', 'default_value')

# 安全的配置访问
redis_enabled = get_config('redis.enabled', False)
if redis_enabled:
    redis_config = get_redis_config()
```

### 5. 配置缓存和重新加载

```python
# 重新加载配置（清除缓存）
from config.unified_config import reload_config
reload_config()

# 配置会自动缓存，提高访问性能
config1 = get_config()  # 从文件加载
config2 = get_config()  # 从缓存获取
```

## 迁移检查清单

### 必须迁移的代码模式

- [ ] 直接读取JSON配置文件的代码
- [ ] 导入`config.redis_sizing`等Python配置模块的代码
- [ ] 硬编码配置文件路径的代码
- [ ] 重复的配置加载逻辑

### 推荐迁移的代码模式

- [ ] 配置验证逻辑
- [ ] 配置缓存逻辑
- [ ] 环境相关的配置选择逻辑

### 可选迁移的代码模式

- [ ] 简单的配置访问（如果已经工作正常）
- [ ] 测试代码中的配置模拟

## 测试迁移结果

运行配置管理测试确保迁移成功：

```bash
# 运行集成测试
docker compose exec app python -m pytest tests/test_config_integration.py -v

# 运行单元测试
docker compose exec app python -m pytest tests/test_unified_config.py -v
```

## 常见问题

### Q: 旧的配置文件还能使用吗？
A: 是的，配置整合脚本会保留原始文件的备份，但建议使用统一接口访问配置。

### Q: 如何处理配置文件更新？
A: 使用`reload_config()`函数重新加载配置，或重启应用程序。

### Q: 新接口的性能如何？
A: 新接口使用缓存机制，首次加载后的访问性能更好。

### Q: 如何添加新的配置项？
A: 直接在主配置文件`config/config.json`中添加，然后调用`reload_config()`。

### Q: 配置验证如何处理？
A: 统一配置接口提供了类型安全的访问方法和默认值处理。

## 回滚计划

如果需要回滚到旧的配置管理方式：

1. 恢复备份的配置文件：
   ```bash
   # 配置文件备份位于 config/backup/ 目录
   cp config/backup/*.json config/
   ```

2. 移除统一配置模块的导入：
   ```python
   # 移除这些导入
   # from config.unified_config import get_config

   # 恢复原始导入
   import json
   with open('config/config.json') as f:
       config = json.load(f)
   ```

3. 重启应用程序

## 支持和帮助

如果在迁移过程中遇到问题：

1. 检查配置文件语法是否正确
2. 运行测试确保功能正常
3. 查看日志了解详细错误信息
4. 参考本指南的示例代码

迁移完成后，您将获得：
- 统一的配置访问接口
- 更好的性能（缓存机制）
- 更强的类型安全
- 向后兼容性保证
- 更容易的配置管理
